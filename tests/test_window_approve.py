"""Approved states and the care of a project in the window: the same records as the console, and nothing is lost on the way."""
from __future__ import annotations

from contextlib import closing
import json
import os
from pathlib import Path
import re
import shutil
import sqlite3
import sys
import threading
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests")]

from kazproof.app import baselines, keeping, workspace
from kazproof.domain import records as r
from kazproof.interfaces.window import home
from kazproof.interfaces.window.actions import approve
from kazproof.project import load_project
from kazproof.report.texts import VALUES
from kazproof.storage import database, recovery
from kazproof.storage.store import Store
from support.browser import CHROME, Browser
from support.window import WindowCase
from test_approving import ApprovalCase

WEB = ROOT / "src/kazproof/interfaces/window/web"
PAGE = (WEB / "pages/approve.js").read_text(encoding="utf-8")


def texts(language: str) -> dict[str, str]:
    return json.loads((WEB / f"texts/approve.{language}.json").read_text(encoding="utf-8"))


def content(folder: Path) -> dict[str, bytes]:
    """Every file with what it holds, so that nothing can change unseen."""
    return {p.relative_to(folder).as_posix(): p.read_bytes() for p in sorted(folder.rglob("*")) if p.is_file()}


class ApproveCase(WindowCase, ApprovalCase):
    """A small project that the window knows, and a twin of it for the console."""

    def setUp(self):
        super().setUp()
        self.state = self.base / ".kazproof"
        self.saves = self.base.parent / f"{self.base.name}-saves"
        self.saves.mkdir()
        self.addCleanup(shutil.rmtree, self.saves, True)
        self.home.set(person="Rana")
        self.project = self.known()

    def twin(self) -> Path:
        """The same project once more, as it is now."""
        place = self.saves / f"twin-{len(list(self.saves.iterdir()))}"
        shutil.copytree(self.base, place, ignore=shutil.ignore_patterns("home"))
        return place / "project.toml"

    def apart(self) -> tuple[Path, Path, Path]:
        """A check that somebody began in the window. Its documents lie outside of the project, and only the permission file says where."""
        docs, rules = self.saves / "Company/Help", self.saves / "Company/Rules"
        for folder, days in ((docs, 30), (rules, 21)):
            folder.mkdir(parents=True)
            (folder / "loans.md").write_text(f"# Loans\n\nReturn a book within {days} days.\n", encoding="utf-8")
        self.job("projects.new", place=str(self.saves), name="Library check", documents=[{"path": str(docs)}], deciding=[{"path": str(rules)}], languages=["en"])
        config = self.saves / "Library check/project.toml"
        self.project = self.known(config)
        self.job("projects.first", project=self.project)
        return config, docs, rules

    def told(self, action: str, state: str = "done", /, **given):
        """The result of a piece of work, without its frame."""
        done = self.job(action, state=state, project=self.project, **given)
        return done["outcome"]["result"] if "outcome" in done else done.get("result", done)

    def look(self, action: str, /, **given):
        told = self.ask(action, project=self.project, **given)
        return told["result"] if "command" in told else told

    def refused(self, action: str, words: str, /, **given) -> None:
        """It fails with this sentence, and no file of the project has changed."""
        before = content(self.base)
        told = self.call(f"/api/start/{action}", project=self.project, **given)
        if told["ok"]:
            told = self.told(action, "failed", **given)
        self.assertRegex(told["error"], words)
        self.assertEqual(told["code"], 2, told)
        after = content(self.base)
        self.assertEqual({k: v for k, v in after.items() if not k.startswith("home/")}, {k: v for k, v in before.items() if not k.startswith("home/")})

    def events(self, config: Path | None = None) -> list[tuple]:
        return [(x["number"], x["actor"], x["operation"], x["reason"], x["records"]) for x in self.result("history", config or self.config, "--limit", 200)["changes"]]

    def baselines(self, config: Path | None = None) -> list[dict]:
        """Without what belongs to the second in which it was written."""
        return [{k: v for k, v in x.items() if k not in ("id", "created_at", "revoked_at")} for x in self.result("baseline", "list", config or self.config)["baselines"]]

    def audit(self, *given, code: int | None = None) -> None:
        self.cli("audit", self.config, *given, code=code)

    def saved(self, name: str = "saved") -> Path:
        self.cli("workspace", "backup", self.config, self.saves / name)
        return self.saves / name

    def sql(self, statement: str, *values) -> None:
        with closing(sqlite3.connect(self.state / database.FILE)) as db:
            db.execute(statement, values)
            db.commit()

    def ruin(self) -> None:
        (self.state / database.FILE).write_bytes(b"this is no database any more" * 300)

    def leftovers(self, folder: Path) -> list[str]:
        return [p.name for p in folder.iterdir() if p.name.startswith(".")]


class ApprovedStates(ApproveCase):
    def test_the_whole_way_writes_what_the_console_writes(self):
        self.audit(code=0)
        twin = self.twin()
        kept = self.told("approve.freeze", reason="Before the release")
        self.cli("baseline", "freeze", twin, "--reason", "Before the release", "--actor", "Rana")
        ident = kept["baseline"]["id"]
        self.assertEqual((kept["created"], kept["blockers"]), (True, []))
        self.assertTrue(self.told("approve.verify", id=ident)["verified"])
        self.assertTrue(self.told("approve.promote", id=ident, approver="Omar", label="clean")["promoted"])
        self.cli("baseline", "promote", twin, ident, "--approver", "Omar")
        self.assertEqual(self.baselines(), self.baselines(twin))
        self.assertEqual([x["standing"] for x in self.look("approve.list")["baselines"]], ["", "current"])

        for config in (self.config, twin):  # A page of the product changes, so something moves away.
            settings = config.parent / "product/settings.toml"
            settings.write_text(settings.read_text(encoding="utf-8").replace("30", "20"), encoding="utf-8")
            self.cli("snapshot", config)
            self.cli("audit", config, code=None)
        moved = self.told("approve.compare", earlier="approved")
        self.assertEqual([x["title"] for x in moved["new"]], ["Retention is 30 days."])
        theirs = self.result("baseline", "compare", twin, "--with", "approved", "--limit", 100, code=None)
        for x in (moved, theirs):
            x["earlier"].pop("created_at"), x["earlier"].pop("id"), x["earlier"].pop("baseline", None)
        self.assertEqual(moved, theirs)

        gone = self.told("approve.rollback", reason="Too early")
        self.assertIsNone(gone["current"])
        self.cli("baseline", "rollback", twin, "--reason", "Too early", "--actor", "Rana")
        self.assertEqual(self.baselines(), self.baselines(twin))
        self.assertEqual(self.events(), self.events(twin))

    def test_a_state_is_kept_as_the_last_check_left_it(self):
        self.refused("approve.freeze", "nothing was checked yet")
        self.audit("--as-of", "2027-09-01T00:00:00Z", code=None)
        self.assertEqual(self.look("care.about")["evaluated"], "2027-09-01T00:00:00Z")
        events, runs = len(self.events()), self.look("care.runs")
        self.told("approve.freeze")
        self.assertEqual([x[2] for x in self.events()][:len(self.events()) - events], ["baseline"])
        self.assertEqual((self.look("care.runs"), self.look("care.about")["evaluated"]), (runs, "2027-09-01T00:00:00Z"), "nothing was evaluated again for another day")

    def test_only_somebody_else_approves(self):
        self.audit(code=0)
        ident = self.told("approve.freeze")["baseline"]["id"]
        self.refused("approve.promote", "another person has to approve", id=ident, approver="Rana", label="clean")
        self.refused("approve.promote", "needs --until", id=ident, approver="Omar", label="provisional", reason="Two points are open")
        self.refused("approve.promote", "needs --reason", id=ident, approver="Omar", label="provisional", until="2099-01-31T23:59:59Z")
        self.refused("approve.promote", "in the future", id=ident, approver="Omar", label="provisional", until="2001-01-31T23:59:59Z", reason="Late")
        self.refused("approve.promote", "expected one of|has to be one of|label", id=ident, approver="Omar", label="audit")
        self.refused("approve.rollback", "no baseline is approved", reason="Nothing is there")
        self.assertTrue(self.told("approve.promote", id=ident, approver="Omar", label="provisional", until="2099-01-31T23:59:59Z", reason="Two points are open")["promoted"])

    def test_what_is_open_stops_an_approval(self):
        self.product(20, 5)
        self.cli("snapshot", self.config)
        self.audit()
        kept = self.told("approve.freeze")
        self.assertIn("findings that are not closed", [x["reason"] for x in kept["blockers"]])
        before = self.events()
        refused = self.told("approve.promote", id=kept["baseline"]["id"], approver="Omar", label="clean")
        self.assertFalse(refused["promoted"])
        self.assertEqual(refused["blockers"], kept["blockers"])
        self.assertEqual(self.events(), before)

    def test_words_of_a_person_never_become_options(self):
        self.audit(code=0)
        ident = self.told("approve.freeze", reason="--actor=Somebody")["baseline"]["id"]
        self.assertEqual(self.events()[0][1:4], ("Rana", "baseline", "--actor=Somebody"))
        self.told("approve.promote", id=ident, approver="--label=provisional", label="clean", reason="-h")
        self.assertEqual(self.events()[0][1:4], ("--label=provisional", "promote", "-h"))
        for name in ("approve.verify", "approve.promote"):
            self.refused(name, "is no name", id="--help", **({"approver": "Omar", "label": "clean"} if name == "approve.promote" else {}))


class Backups(ApproveCase):
    def test_a_backup_is_the_one_of_the_console_and_is_remembered(self):
        self.audit(code=0)
        self.assertIsNone(self.look("care.about")["backup"])
        done = self.told("care.backup", folder=str(self.saves), name="monday")
        theirs = self.saved("console")
        mine, other = (json.loads((x / recovery.MANIFEST).read_text(encoding="utf-8")) for x in (self.saves / "monday", theirs))
        self.assertEqual({k: v for k, v in mine.items() if k not in ("created_at", "database")}, {k: v for k, v in other.items() if k not in ("created_at", "database")})
        self.assertEqual((done["looked"]["problems"], done["looked"]["own"], done["looked"]["since"]), ([], True, 0))
        self.assertEqual(done["looked"], self.result("workspace", "saved", self.config, self.saves / "monday"))
        note = self.look("care.about")["backup"]
        self.assertEqual((note["folder"], note["there"], note["events"]), (str(self.saves / "monday"), True, len(self.events())))
        shutil.rmtree(self.saves / "monday")
        self.assertFalse(self.look("care.about")["backup"]["there"])
        for damage in ("not JSON", "[]", '{"%s": {"folder": 7}}' % self.project, '{"%s": 1}' % self.project):
            (self.home.place / home.SAVED).write_text(damage, encoding="utf-8")
            self.assertIsNone(self.look("care.about")["backup"], damage)

    def test_a_backup_overwrites_nothing(self):
        self.write("../%s/taken.txt" % self.saves.name, "a letter")
        (self.saves / "empty").mkdir()
        for name, words in (("taken.txt", "is a file, name a folder"), ("empty", "already exists")):
            self.refused("care.backup", words, folder=str(self.saves), name=name)
        self.assertEqual(content(self.saves), {"taken.txt": b"a letter"})
        self.assertEqual(self.leftovers(self.saves), [])

    def test_the_exchange_file_is_the_one_of_the_console(self):
        self.audit(code=0)
        done = self.told("care.exchange", folder=str(self.saves), name="monday")
        self.cli("export", self.config, self.saves / "console.zip")
        self.assertEqual(done["file"], str(self.saves / "monday.zip"))
        self.assertEqual((self.saves / "monday.zip").read_bytes(), (self.saves / "console.zip").read_bytes())
        self.assertEqual(done["exported"]["events"], len(self.events()))
        self.refused("care.exchange", "already exists", folder=str(self.saves), name="monday.zip")
        for folder, name, words in ((str(self.base / "help"), "x", "overlaps with the source help"), (str(self.state), "x", "overlaps with the state"), ("saves", "x", "whole path"), (str(self.saves), "../x", "cannot be the name"), (str(self.saves), "", "cannot be the name"), (str(self.saves), ".zip", "cannot be the name of a file")):
            with self.subTest(folder=folder, name=name):
                self.refused("care.exchange", words, folder=folder, name=name)
        self.cli("export", self.config, self.base / "help/x.zip", code=2)  # The console may not turn the text of all documents into a document either.
        self.assertEqual({p.name for p in self.saves.iterdir()}, {"monday.zip", "console.zip"})

    def test_nothing_is_written_among_documents_outside_of_the_project(self):
        """Every check that somebody begins in the window has such folders, and only the permission file says where they lie. The file with the text of all documents was written among them."""
        config, docs, rules = self.apart()
        before = content(self.saves / "Company")
        for action, name in (("care.exchange", "x"), ("care.backup", "x")):
            for folder in (docs, rules):
                with self.subTest(action, folder=folder.name):
                    self.refused(action, "overlaps with the source", folder=str(folder), name=name)
        allowed = self.home.permissions(config)
        self.cli("export", config, docs / "x.zip", "--permissions", allowed, code=2)
        self.cli("workspace", "backup", config, docs / "x", "--permissions", allowed, code=2)
        self.assertEqual(content(self.saves / "Company"), before)
        self.assertTrue(Path(self.told("care.exchange", folder=str(self.saves / "Company"), name="beside")["file"]).is_file())
        self.assertEqual(self.told("care.backup", folder=str(self.saves), name="looked")["saved"]["unlooked"], "")
        allowed.write_text("damaged", encoding="utf-8")  # A backup is what somebody needs then.
        done = self.told("care.backup", folder=str(self.saves), name="saved")
        self.assertEqual(done["looked"]["problems"], [])
        self.assertIn("Nobody looked whether the copy lies among documents", done["saved"]["unlooked"])
        self.assertIn("Nobody looked whether the copy lies among documents", self.cli("workspace", "backup", config, self.saves / "again", "--permissions", allowed))

    def test_an_exchange_file_for_another_history_is_refused_before_the_import(self):
        """Somebody checked on the other computer before the import. The preview promised numbers, and the import then failed with the IDs of records."""
        self.audit(code=0)
        there = self.saves / "there"
        shutil.copytree(self.base, there, ignore=shutil.ignore_patterns("home", ".kazproof"))
        self.cli("compare", self.config, code=None)
        self.audit()
        file = self.told("care.exchange", folder=str(self.saves), name="monday")["file"]
        config = there / "project.toml"
        self.cli("init", config)
        self.write("help/en/another.md", "# Another\n\nRecords are kept for 9 days.\n")
        shutil.copytree(self.base / "help", there / "help", dirs_exist_ok=True)
        self.cli("compare", config, code=None)
        before = content(there)
        for more in (("--dry-run",), ()):
            self.cli("import", config, file, *more, code=2)
            self.assertIn("holds other data than the export", self.stderr)
        self.assertEqual(content(there), before)
        self.project = self.known(config)
        self.refused("import.try", "holds other data than the export", archive=file)
        self.assertFalse(self.result("import", self.config, file, "--dry-run")["activated"])  # The same history fits, also if it went on.

    def test_hostile_places_are_refused(self):
        def refused(folder: str, name: str = "copy", words: str = "") -> None:
            with self.subTest(folder=folder, name=name):
                self.refused("care.backup", words or "whole path|no such folder", folder=folder, name=name)
        there = str(self.saves)
        for folder in ("", " ", ".", "saves", "../saves", "~", "--help", "-", f"{there}{os.sep}..{os.sep}{self.saves.name}", "\\\\server\\share", "//server/share", "\\\\?\\" + there, "\\\\.\\C:\\", "file:///" + there):
            refused(folder)
        for folder in (there + "\0", there + "\nx", "\u202e" + there, there + "\u202e"):
            refused(folder, words="whole path")
        for folder in (str(self.saves / "missing"), str(self.config)):
            refused(folder, words="no such folder")
        if os.name == "nt":
            for folder in ("C:", "C:x", "\\", "/"):
                refused(folder)
        for name in ("", " ", ".", "..", "a/b", "a\\b", "../x", "/x", "C:x", "x:stream", "a*", "a?", "a|b", "a\0b", "a\nb", "a\u202eb", "nul", "CON.txt", "com1", "x.", "x" * 121):
            refused(there, name, "cannot be the name of a folder")
        refused(str(self.base / "help"), words="overlaps with the source help")
        refused(str(self.state), words="overlaps with the state")
        self.assertEqual(list(self.saves.iterdir()), [])
        self.told("care.backup", folder=f"  {there}  ", name="--help")  # A control: this one is allowed, and it stays a name.
        self.assertEqual([p.name for p in self.saves.iterdir()], ["--help"])

    def test_a_stopped_backup_leaves_nothing_behind(self):
        """The person presses Stop while the files are copied."""
        reached, go = threading.Event(), threading.Event()
        plain = recovery.size

        def slow(path: Path) -> int:
            if path.name.startswith(".kazproof-backup-"):
                reached.set()
                go.wait(20)
            return plain(path)
        with patch.object(recovery, "size", slow):
            told = self.call("/api/start/care.backup", project=self.project, folder=str(self.saves), name="copy")
            self.assertTrue(reached.wait(20))
            self.assertEqual(len(self.leftovers(self.saves)), 1)  # A control: it was at work.
            self.call(f"/api/jobs/{told['job']}/stop")
            go.set()
            for _ in range(400):
                now = json.loads(self.send("GET", f"/api/jobs/{told['job']}")[2])
                if now["state"] not in ("waiting", "running"):
                    break
                threading.Event().wait(0.02)
        self.assertEqual((now["state"], now["code"]), ("stopped", 130))
        self.assertEqual(list(self.saves.iterdir()), [])
        self.assertIsNone(self.look("care.about")["backup"])
        self.assertTrue(self.told("care.backup", folder=str(self.saves), name="copy"))

    def test_a_full_disk_leaves_nothing_behind(self):
        with patch.object(recovery, "write_atomic", side_effect=OSError(28, "No space left on device")):
            done = self.told("care.backup", "failed", folder=str(self.saves), name="copy")
        self.assertEqual((done["code"], done["error"]), (2, "No space left on device"))
        self.assertEqual(list(self.saves.iterdir()), [])


class Restores(ApproveCase):
    def setUp(self):
        super().setUp()
        self.audit(code=0)
        self.copy = self.saved()
        self.then = self.events()
        self.told("approve.freeze", reason="After the backup")

    def test_a_trial_changes_nothing_in_the_project(self):
        before = content(self.state)
        done = self.told("care.trial", backup=str(self.copy), folder=str(self.saves), name="trial")
        self.assertEqual((done["checked"]["problems"], done["checked"]["events"]), ([], len(self.then)))
        self.assertEqual(content(self.state), before)
        self.assertTrue((self.saves / "trial" / database.FILE).is_file())
        self.refused("care.trial", "already exists", backup=str(self.copy), folder=str(self.saves), name="trial")
        self.refused("care.trial", "backup.json is missing", backup=str(self.saves), folder=str(self.saves), name="other")
        self.refused("care.trial", "overlaps", backup=str(self.copy), folder=str(self.base / "help"), name="other")
        self.assertEqual(self.leftovers(self.saves), [])

    def test_a_restore_keeps_the_present_state_and_can_be_undone(self):
        self.cli("workspace", "restore", self.config, self.copy, code=2)  # Without the option nothing is replaced.
        self.assertIn("already exists", self.stderr)
        twin, now = self.twin(), self.events()
        self.assertEqual(self.told("care.look", backup=str(self.copy))["since"], 1)
        done = self.told("care.restore", backup=str(self.copy))
        self.assertEqual(done, self.result("workspace", "restore", twin, self.copy, "--aside"))
        self.assertEqual(done["aside"], ".kazproof-before-restore-1")
        self.assertEqual((self.events(), self.events(twin)), (self.then, self.then))
        self.assertEqual([(x["name"], x["kind"]) for x in self.look("care.about")["needless"]], [(done["aside"], "former")])
        again = self.told("care.swap", name=done["aside"])
        self.assertEqual(self.events(), now)
        self.told("care.swap", name=again["aside"])
        self.assertEqual(self.events(), self.then)
        self.refused("care.swap", "there is no former state", name=done["aside"] + "x")
        self.refused("care.swap", "there is no former state", name="help")

    def test_a_restore_that_cannot_finish_changes_nothing(self):
        def refused(words: str) -> None:
            self.refused("care.restore", words, backup=str(self.copy))
            self.assertEqual(self.leftovers(self.base), [".kazproof"])
        moves = recovery._patient_move
        with patch.object(recovery, "_patient_move", side_effect=lambda a, b: moves(a, b) if a == self.state else (_ for _ in ()).throw(OSError(13, "Access is denied"))):
            refused("Access is denied")  # The new state cannot take the place, so the former one is back.
        manifest = json.loads((self.copy / recovery.MANIFEST).read_text(encoding="utf-8"))
        for changed, words in (({"project": "other"}, "."), ({"events": manifest["events"] + 1}, "does not end where"), ({"events": "9"}, "manifest is damaged"), ({"created_at": "<b>now</b>"}, "manifest is damaged"), ({"schema": 9}, "unsupported schema"), ({"blobs": ["../../x"]}, "incomplete|SHA-256")):
            (self.copy / recovery.MANIFEST).write_text(json.dumps({**manifest, **changed}), encoding="utf-8")
            if changed != {"project": "other"}:  # Only what the database says counts, and a foreign one stands in the next test.
                refused(words)
        good = (self.copy / database.FILE).read_bytes()
        (self.copy / database.FILE).write_bytes(b"no database" * 99)
        (self.copy / recovery.MANIFEST).write_text(json.dumps({**manifest, "database": recovery.digest_bytes(b"no database" * 99)}), encoding="utf-8")
        refused("^backup ")
        (self.copy / database.FILE).write_bytes(good)
        (self.copy / recovery.MANIFEST).write_text(json.dumps(manifest), encoding="utf-8")
        blob = next(p for p in (self.copy / "blobs").rglob("*") if p.is_file())
        blob.write_bytes(b"altered")
        looked = self.told("care.look", backup=str(self.copy))
        self.assertEqual(len(looked["problems"]), 1)
        refused("backup is incomplete")

    def test_a_backup_of_another_project_is_not_used(self):
        other = self.saves / "other"
        shutil.copytree(self.base, other, ignore=shutil.ignore_patterns("home", ".kazproof"))
        config = other / "project.toml"
        config.write_text(config.read_text(encoding="utf-8").replace("sample-help", "somebody-else"), encoding="utf-8")
        self.cli("init", config)
        self.cli("workspace", "backup", config, self.saves / "foreign")
        looked = self.told("care.look", backup=str(self.saves / "foreign"))
        self.assertEqual((looked["own"], looked["since"], looked["problems"]), (False, None, ["this backup belongs to project somebody-else"]))
        self.refused("care.restore", "belongs to project somebody-else", backup=str(self.saves / "foreign"))
        self.refused("care.repair", "belongs to project somebody-else", backup=str(self.saves / "foreign"))

    def test_nobody_loses_the_state_under_their_hands(self):
        """Another program works with it, for example a check in a terminal."""
        with closing(sqlite3.connect(self.state / database.FILE, isolation_level=None)) as db:
            db.execute("BEGIN IMMEDIATE")
            with patch.object(recovery, "_patient_move", side_effect=AssertionError("moved")):  # Other systems than Windows would let it go.
                told = self.told("care.restore", "failed", backup=str(self.copy))
            self.assertIn("another program is using this workspace", told["error"])
            db.execute("ROLLBACK")
        self.assertEqual(self.leftovers(self.base), [".kazproof"])
        self.assertEqual(len(self.events()), len(self.then) + 1)

    def test_only_what_is_named_goes(self):
        self.told("care.restore", backup=str(self.copy))
        young, old = self.base / ".kazproof-restore-young", self.base / ".kazproof-backup-old"
        for folder in (young, old):
            (folder / "blobs").mkdir(parents=True)
            (folder / "blobs/x").write_bytes(b"12345")
        os.utime(old, (1, 1))
        self.write(".kazproof-before-restore-1x/a", "mine")
        self.write(".kazproof-before-restore-7", "a file")
        known = {x["name"]: x for x in self.look("care.about")["needless"]}
        self.assertEqual({k: v["kind"] for k, v in known.items()}, {".kazproof-before-restore-1": "former", old.name: "unfinished"})
        self.assertEqual(known[old.name]["bytes"], 5)
        for names in ([], [""], [".."], ["."], [".kazproof"], ["blobs"], ["help"], [str(self.base / "help")], ["../" + self.base.name], ["backups/../blobs"], [young.name], [".kazproof-before-restore-1x"], [".kazproof-before-restore-7"], [old.name, "help"]):
            with self.subTest(names=names):
                self.refused("care.tidy", "nothing that can be removed|name what to remove|is no name", names=names)
        twin = self.twin()
        os.utime(twin.parent / old.name, (1, 1))
        rest = {k: v for k, v in content(self.base).items() if not k.startswith((".kazproof-before-restore-1/", old.name + "/", "home/"))}
        done = self.told("care.tidy", names=[".kazproof-before-restore-1", old.name])
        self.assertEqual(done, self.result("workspace", "tidy", twin, ".kazproof-before-restore-1", old.name))
        self.assertEqual({k: v for k, v in content(self.base).items() if not k.startswith("home/")}, rest)
        self.assertEqual(self.look("care.about")["needless"], [])

    def test_a_computer_that_stops_between_the_two_moves_loses_nothing(self):
        """Then the state stands only under its new name. Nothing may call that a beginning or offer to remove it."""
        now, kept = self.events(), ".kazproof-before-restore-1"
        os.rename(self.state, self.base / kept)  # What is on the disk then.
        about = self.result("workspace", "status", self.config, code=1)
        self.assertEqual((about["condition"], [x["name"] for x in about["needless"]]), ("missing", [kept]))
        self.assertIn(f"Can be put back with kazproof workspace swap: {kept}", self.cli("workspace", "status", self.config, code=1))
        self.assertNotIn("Can be removed", self.cli("workspace", "status", self.config, code=1))
        for words in (("status",), ("documents",), ("init",), ("audit",), ("history",)):
            with self.subTest(words):
                self.cli(words[0], self.config, *words[1:], code=2)
                self.assertIn(kept, self.stderr)
                self.assertIn("workspace swap", self.stderr)
        self.assertFalse(self.state.exists())
        self.refused("care.tidy", "what is left of its history stays", names=[kept])
        self.refused("results.check", "workspace swap")
        self.told("care.swap", name=kept)
        self.assertEqual(self.events(), now)

    def test_a_former_state_stays_while_the_present_one_is_damaged(self):
        self.told("care.restore", backup=str(self.copy))
        self.ruin()
        self.refused("care.tidy", "what is left of its history stays", names=[".kazproof-before-restore-1"])
        ruined = self.told("care.swap", name=".kazproof-before-restore-1")["aside"]
        self.told("care.tidy", names=[ruined])  # The damaged one, which nothing needs.
        self.assertEqual(self.leftovers(self.base), [".kazproof"])

    def test_a_link_is_not_followed_when_something_is_removed(self):
        former = self.base / ".kazproof-before-restore-1"
        try:
            os.symlink(self.base / "help", former, target_is_directory=True)
        except OSError:
            self.skipTest("this account may not make links")
        self.assertEqual(self.look("care.about")["needless"], [])
        former.unlink()
        former.mkdir()
        os.symlink(self.base / "help", former / "blobs", target_is_directory=True)
        self.told("care.tidy", names=[former.name])
        self.assertTrue((self.base / "help/guide.md").is_file())


class Damage(ApproveCase):
    def test_a_damaged_state_is_explained_and_a_backup_helps(self):
        self.audit(code=0)
        copy, before = self.saved(), self.events()
        self.ruin()
        about = self.look("care.about")
        self.assertEqual((about["condition"], about["last"], about["evaluated"], about["format"]), ("damaged", None, None, None))
        self.assertEqual({k: v for k, v in about.items() if k not in ("backup", "project_folder")}, self.result("workspace", "status", self.config, code=1))
        self.assertIn("cannot open the workspace database", self.ask("approve.list", ok=False, project=self.project)["error"])
        self.refused("care.backup", "cannot open the workspace database", folder=str(self.saves), name="copy")
        looked = self.told("care.look", backup=str(copy))
        self.assertEqual((looked["problems"], looked["since"]), ([], None))
        self.assertEqual(self.told("care.trial", backup=str(copy), folder=str(self.saves), name="trial")["checked"]["problems"], [])
        ruined = (self.state / database.FILE).read_bytes()
        done = self.told("care.restore", backup=str(copy))
        self.assertEqual(self.events(), before)
        self.assertEqual((self.base / done["aside"] / database.FILE).read_bytes(), ruined, "the damaged state is kept as it was")

    def test_without_a_backup_the_project_begins_again_and_nothing_is_deleted(self):
        self.ruin()
        twin, before = self.twin(), content(self.state)
        done = self.told("care.anew")
        self.assertEqual(done, self.result("init", twin, "--aside", "--actor", "Rana"))
        self.assertEqual(content(self.base / done["aside"]), before)
        self.assertEqual(self.look("care.about")["condition"], "ready")
        self.assertEqual([x[1:3] for x in self.events()], [("Rana", "init")])

    def test_a_beginning_that_fails_leaves_the_state(self):
        before = content(self.state)
        with patch.object(recovery.Store, "create", side_effect=OSError(28, "No space left on device")):
            self.told("care.anew", "failed")
        self.assertEqual((content(self.state), self.leftovers(self.base)), (before, [".kazproof"]))

    def test_every_other_form_is_told(self):
        def form() -> str:
            return self.look("care.about")["condition"]
        self.assertEqual(form(), "ready")
        config = self.config.read_text(encoding="utf-8")
        self.write("project.toml", config.replace("sample-help", "renamed"))
        self.assertEqual((form(), self.look("care.about")["detail"]), ("another", "It belongs to sample-help"))
        self.write("project.toml", config)
        self.sql(f"PRAGMA user_version={database.VERSION + 1}")
        self.assertEqual(form(), "newer")
        self.refused("care.upgrade", "newer than this release")
        self.sql(f"PRAGMA user_version={database.VERSION}")
        self.sql("PRAGMA application_id=7")
        self.assertEqual(form(), "another")
        shutil.rmtree(self.state)
        self.assertEqual(form(), "missing")
        self.assertIsNone(self.told("care.anew")["aside"])
        self.assertEqual(form(), "ready")
        self.config.unlink()
        self.assertIn("project.toml", self.ask("care.about", ok=False, project=self.project)["error"])

    def test_an_altered_file_comes_back_and_later_decisions_stay(self):
        self.audit(code=0)
        copy = self.saved()
        self.told("approve.freeze", reason="After the backup")
        events = self.events()
        blobs = {p: p.read_bytes() for p in (self.state / "blobs").rglob("*") if p.is_file() and (copy / p.relative_to(self.state)).is_file()}
        lists = [p for p, data in blobs.items() if data.startswith(b'{"adapter"')]
        for blob, more in ((next(p for p in blobs if p not in lists), []), (lists[0], ["more content can be missing, because what names it is damaged"])):
            with self.subTest(blob.name):
                self.altered(blob, blobs[blob], copy, events, more)

    def altered(self, blob: Path, good: bytes, copy: Path, events: list, more: list[str]) -> None:
        """`more` is what the check also says if the file names others."""
        blob.write_bytes(b"altered")
        twin = self.twin()
        found = self.told("care.check")
        self.assertEqual((found["problems"][1:], found["advice"]), (more, ["repair"]))
        self.assertEqual(found, self.result("workspace", "check", twin, code=1))
        wrong = copy / blob.relative_to(self.state)
        wrong.write_bytes(b"altered too")
        left = self.told("care.repair", backup=str(copy))
        self.assertEqual((left["repaired"], len(left["left"])), (0, 1), "a wrong file never comes in")
        wrong.write_bytes(good)
        done = self.told("care.repair", backup=str(copy))
        self.assertEqual(done, self.result("workspace", "repair", twin, copy))
        self.assertEqual((done["repaired"], done["left"], self.events()), (1, [], events))
        self.assertEqual(self.told("care.check")["problems"], [])

    def test_lists_for_searching_are_written_again(self):
        self.sql("DELETE FROM head")
        self.assertEqual(self.told("care.check")["advice"], ["rebuild"])
        self.told("care.rebuild")
        self.assertEqual(self.told("care.check")["problems"], [])

    def test_a_damaged_history_needs_a_backup(self):
        self.sql("DROP TRIGGER IF EXISTS event_update")
        self.sql("UPDATE event SET reason='another' WHERE seq=2")
        self.assertEqual(self.told("care.check")["advice"], ["restore"])
        self.assertEqual({workspace.helps(x) for x in ("missing content " + "a" * 64, "the lookup index differs from history, run kazproof workspace rebuild", "event 2 does not match its digest", "more content can be missing")}, {"repair", "rebuild", "restore", ""})


class Formats(ApproveCase):
    def old(self, number: int) -> None:
        shutil.rmtree(self.state)
        (self.state / "blobs").mkdir(parents=True)
        with closing(sqlite3.connect(self.state / database.FILE)) as db:
            db.executescript((ROOT / f"tests/fixtures/format-{number}.sql").read_text(encoding="utf-8"))

    def test_an_older_state_is_converted_and_the_old_one_stays(self):
        for number in (1, database.VERSION - 1):
            with self.subTest(format=number):
                self.old(number)
                about = self.look("care.about")
                self.assertEqual((about["condition"], about["format"], about["current"]), ("older", number, database.VERSION))
                self.assertIn("needs kazproof workspace upgrade", self.ask("approve.list", ok=False, project=self.project)["error"])
                twin = self.twin()
                done = self.told("care.upgrade")
                self.assertEqual(done, self.result("workspace", "upgrade", twin))
                self.assertEqual(done["backup"], f"backups/before-format-{number + 1}.sqlite3")
                with closing(sqlite3.connect(self.state / done["backup"])) as db:
                    self.assertEqual(db.execute("PRAGMA user_version").fetchone()[0], number)
                about = self.look("care.about")
                self.assertEqual((about["condition"], [(x["name"], x["kind"]) for x in about["needless"]]), ("ready", [(done["backup"], "database")]))
                self.assertEqual(self.events(), self.events(twin))
                self.told("care.tidy", names=[done["backup"]])
                self.assertFalse((self.state / done["backup"]).exists())

    def test_a_backup_of_an_older_state_can_be_restored(self):
        self.old(3)
        self.cli("workspace", "upgrade", self.config)
        events, copy = self.events(), self.saved()
        old = self.state / "backups/before-format-4.sqlite3"
        manifest = json.loads((copy / recovery.MANIFEST).read_text(encoding="utf-8"))
        shutil.copyfile(old, copy / database.FILE)  # An older version would have written it like this.
        manifest["database"] = recovery.digest_bytes(old.read_bytes())
        (copy / recovery.MANIFEST).write_text(json.dumps(manifest), encoding="utf-8")
        looked = self.told("care.look", backup=str(copy))
        self.assertEqual((looked["format"], looked["problems"]), (3, []))
        self.told("care.restore", backup=str(copy))
        self.assertEqual((self.look("care.about")["condition"], self.events()), ("ready", events))


class History(ApproveCase):
    def test_changes_are_paged_and_complete(self):
        self.audit(code=0)
        whole, found, before = self.events(), [], {}
        while True:
            told = self.look("care.history", limit=3, **before)
            found += [(x["number"], x["actor"], x["operation"], x["reason"], x["records"]) for x in told["changes"]]
            if told["next"] is None:
                break
            before = {"before": told["next"]}
        self.assertEqual(found, whole)
        self.assertEqual([x[0] for x in whole], list(range(told["total"], 0, -1)))
        one = next(x for x in whole if x[2] == "claims")
        told = self.look("care.change", number=one[0])
        self.assertEqual(told, self.result("history", self.config, one[0]))
        self.assertIn("Retention is 30 days.", [x["title"] for x in told["records"]])
        self.assertEqual(len(told["records"]) + told["more"], one[4])
        for number in (0, -1, len(whole) + 1, 10 ** 30):
            self.assertRegex(self.ask("care.change", ok=False, project=self.project, number=number)["error"], "there is no change|is no name")
        for given in ({"limit": 0}, {"limit": 201}, {"limit": -1}):
            self.assertIn("expects a number", self.ask("care.history", ok=False, project=self.project, **given)["error"])
        self.assertEqual([self.look("care.history", before=x)["changes"] for x in (1, 0, -10 ** 30)], [[], [], []])
        self.assertEqual(self.look("care.history", before=10 ** 30)["changes"], self.look("care.history")["changes"])

    def test_runs_are_paged_and_one_is_told_in_detail(self):
        for day in range(1, 6):
            self.audit("--as-of", f"2027-08-0{day}T00:00:00Z", code=None)
        whole = [x["id"] for x in self.result("runs", self.config)["runs"]][::-1]
        found, before = [], {}
        while True:
            told = self.look("care.runs", limit=2, **before)
            found += [x["id"] for x in told["runs"]]
            if told["next"] is None:
                break
            before = {"before": told["next"]}
        self.assertEqual(found, whole)
        self.assertGreaterEqual(len(whole), 5)
        told = self.look("care.run", id=whole[0])
        self.assertEqual((told["run"]["status"], told["run"]["moment"]), ("completed", "2027-08-05T00:00:00Z"))
        wrote, last = set(), 0
        for ident in whole[::-1]:
            told = self.look("care.run", id=ident)
            for x in told["changes"]:  # All of this may have happened in one second, and still no change belongs to two runs that followed each other.
                self.assertTrue(told["run"]["started_at"] <= x["time"] <= told["run"]["finished_at"])
                self.assertGreater(x["number"], last)
                last = x["number"]
            self.assertEqual(told["changes"], self.result("runs", self.config, ident)["changes"])
            wrote |= {x["operation"] for x in told["changes"]}
        self.assertIn("audit", wrote)
        self.assertIn("Stored while it was under way:", self.cli("runs", self.config, next(x for x in whole if self.look("care.run", id=x)["changes"])))
        with closing(Store.open(load_project(self.config).state)) as store:
            store.start_run("idle", "a" * 64, owner="kim").finish("completed")
        self.assertIn("Nothing was stored while it was under way", self.cli("runs", self.config, self.look("care.runs")["runs"][0]["id"]))
        self.assertFalse(self.ask("care.run", ok=False, project=self.project, id="run:none")["ok"])
        self.assertFalse(self.ask("care.runs", ok=False, project=self.project, before="--help")["ok"])


class Words(unittest.TestCase):
    """The page translates what the program says. A new word in the program has to come here too."""

    def table(self, name: str) -> list[str]:
        """The keys or the entries of a table in the page."""
        text = re.search(rf"^const {name} = (\[.*?\]|\{{.*?\}});$", PAGE, re.S | re.M)[1]
        return re.findall(r'"((?:[^"\\]|\\.)*)":' if text.startswith("{") else r'"([^"]*)"', text)

    def test_every_reason_has_a_text(self):
        source = Path(baselines.__file__).read_text(encoding="utf-8")
        used = re.findall(r'^\s+add\(.*, "([^"]+)"\)$', source, re.M) + re.findall(r'"reason": "([^"]+)"', source)
        self.assertGreater(len(used), 18)
        self.assertEqual(set(self.table("OPEN")), set(used))

    def test_every_operation_and_kind_has_a_text(self):
        used = set()
        for path in (ROOT / "src/kazproof").rglob("*.py"):
            source = path.read_text(encoding="utf-8")
            used |= set(re.findall(r'\.(?:change|start_run)\("([a-z]+)"', source))
            for name in set(re.findall(r"\.(?:change|start_run)\((\w+), (?:actor|owner)=", source)):  # a name that is chosen before
                used |= {x for pair in re.findall(rf'\b{name}(?:: str)? ?= ?"([a-z]+)"|\b{name} = .*"([a-z]+)" if \w+ else "([a-z]+)"$', source, re.M) for x in pair if x}
        self.assertLessEqual({"accept", "dismiss", "pair", "inventory", "anchor"}, used)
        self.assertGreater(len(used), 20)
        self.assertEqual(used - set(self.table("DID")), set())
        self.assertEqual(set(r.KINDS) - set(self.table("KINDS")), {"run", "event"}, "these two are never written by a change")
        self.assertEqual(set(self.table("QUESTIONS")), set(VALUES["open"]))
        self.assertEqual(set(re.findall(r"(\w+): \"", re.search(r"^const RUNS = \{(.*)\};$", PAGE, re.M)[1])), set(r.RUN_STATUS) if hasattr(r, "RUN_STATUS") else {"completed", "running", "staged", "failed", "cancelled", "abandoned"})

    def test_every_refusal_that_is_explained_exists(self):
        source = "\n".join(p.read_text(encoding="utf-8") for p in (ROOT / "src/kazproof").rglob("*.py")) + "No space left"
        said = re.findall(r'\["([^"]+)", "(\w+)"\]', re.search(r"^const SAID = \[(.*?)^\];$", PAGE, re.S | re.M)[1])
        self.assertGreater(len(said), 30)
        source = source.replace("{Path(error.filename).name}", "backup.json")
        self.assertEqual([words for words, _ in said if words not in source], [])
        for language in ("en", "ar"):
            self.assertEqual({f"approve.said.{name}" for _, name in said} - set(texts(language)), set())

    def test_built_keys_have_a_text(self):
        """Keys that the page puts together, which no search for whole keys can find."""
        known = {f"did.{x}" for x in self.table("DID")} | {f"kind.{x}" for x in self.table("KINDS")} | {f"question.{x}" for x in self.table("QUESTIONS")}
        known |= {f"open.{x}" for x in re.findall(r': "(\w+)"', re.search(r"^const OPEN = \{(.*?)\};$", PAGE, re.S | re.M)[1])}
        known |= {f"form.{x}" for x in keeping.CONDITIONS} | {f"form.{x}.about" for x in keeping.CONDITIONS if x not in ("ready", "older")} | {f"advice.{x}{y}" for x in workspace.ADVICE for y in ("", ".about")}
        known |= {f"needless.{x}{y}" for x in ("former", "database", "copies", "unfinished") for y in ("", ".cost")} | {f"needless.{x}.needed" for x in keeping.PAST} | {f"label.{x}{y}" for x in approve.LABELS for y in ("", ".about")} | {f"approve.refused.{x}" for x in approve.LABELS}
        known |= {f"since.{x}" for x in (*VALUES["since"], "none")} | {f"standing.{x}" for x in VALUES["kept standing"]} | {f"severity.{x}" for x in VALUES["severity"]} | {f"gate.{x}" for x in ("passed", "failed", "undecided")}
        known |= {f"run.{x}" for x in ("completed", "running", "staged", "failed", "cancelled", "abandoned")} | {f"compare.{x}" for x in ("new", "changed", "settled", "questions")} | {f"step.{x}{y}" for x in ("freeze", "approve", "compare") for y in ("", ".about")}
        known |= {f"{x}{y}" for x in ("backup", "exchange", "restore", "check", "clean", "history") for y in ("", ".about")} | {f"exchange.there.{x}" for x in (1, 2, 3, 4)} | {f"{x}.{y}" for x in ("history", "runs") for y in ("title", "tab", "none", "open")} | {"said.stopped", "said.defect", "said.other"}
        for language in ("en", "ar"):
            self.assertEqual(sorted(x for x in known if f"approve.{x}" not in texts(language)), [], language)
        known |= {f"said.{x}" for x in re.findall(r'", "(\w+)"\]', re.search(r"^const SAID = \[(.*?)^\];$", PAGE, re.S | re.M)[1])}
        literal = set(re.findall(r'"approve\.([\w.]+)"', PAGE + (WEB / "app.js").read_text(encoding="utf-8")))
        self.assertEqual(sorted(x for x in texts("en") if x.removeprefix("approve.") not in known | literal), [], "no text without a use")

    def test_names_of_values_are_those_of_the_reports(self):
        for n, language in enumerate(("en", "ar")):
            told = texts(language)
            for ours, theirs in (("since", "since"), ("severity", "severity"), ("standing", "kept standing"), ("question", "open")):
                for key, value in VALUES[theirs].items():  # The words of the window have one word for a document, the report has two.
                    self.assertEqual(told[f"approve.{ours}.{key}"], value[n])

    def test_no_word_of_a_document_can_become_markup(self):
        self.assertNotRegex(PAGE, r"innerHTML|outerHTML|insertAdjacent|document\.write|\bstyle(=|: [^\"])")


@unittest.skipUnless(CHROME, "no browser")
class InTheBrowser(ApproveCase):
    def setUp(self):
        super().setUp()
        self.words = texts("en")

    def t(self, key: str, **values) -> str:
        return self.words[f"approve.{key}"].format(**values)

    def go(self, page: Browser, place: str) -> None:
        turn = page.js("document.body.dataset.ready ?? ''")
        if turn and "127.0.0.1" in page.js("location.host"):
            page.js(f"location.hash = '#/project/{self.project}/{place}'")
        else:
            page.open(self.address(f"/project/{self.project}/{place}"))
        page.wait(f"document.body.dataset.ready && document.body.dataset.ready !== '{turn}' && !!document.querySelector('.content h1')")

    def turned(self, page: Browser, press) -> None:
        turn = page.js("document.body.dataset.ready")
        press()
        page.wait(f"document.body.dataset.ready !== '{turn}'", 60)

    def fine(self, page: Browser) -> None:
        self.assertEqual(page.errors, [])
        self.assertEqual([x for x in page.asked if not x.startswith((f"http://127.0.0.1:{self.port}/", "about:", "data:"))], [])
        self.assertFalse(page.js("document.documentElement.scrollWidth > innerWidth + 1"), "the page is wider than the window")
        self.assertNotRegex(page.text(".content"), r"\b(null|undefined|NaN|\[object)\b|approve\.\w|\{\w+\}")
        self.assertLessEqual(page.js("document.querySelectorAll('.content button.primary').length"), 1, "one next step")
        self.assertEqual(page.js("[...document.querySelectorAll('.content input, .content select, .content textarea')].filter(e => !e.labels?.length).length"), 0, "every field has a name")

    def test_a_state_is_kept_approved_and_taken_back(self):
        hostile = "<img src=x onerror=alert(1)> </p><script>alert(2)</script>"
        with Browser() as page:
            self.go(page, "approve")
            self.assertIn(self.t("now.nothing"), page.text())
            self.audit(code=0)
            self.go(page, "approve/freeze")
            page.fill(".content textarea", hostile)
            page.click("button", self.t("freeze.do"))
            page.wait("!!document.querySelector('.care-answer .card')")
            self.assertIn(self.t("open.none"), page.text())
            self.turned(page, lambda: page.click("button", self.t("step.approve.do")))
            self.assertIn(hostile, page.text())
            self.assertEqual(page.js("document.querySelectorAll('.content img, .content script').length"), 0)
            self.assertIn(self.t("self"), page.text())
            page.click("button.primary", self.t("approve.do"))
            page.wait(f"document.querySelector('.care-form .care-answer').innerText.includes({json.dumps(self.t('who.missing'))})")
            self.fine(page)
            page.fill(".care-form input[type=text]", "Omar")
            self.turned(page, lambda: page.click("button.primary", self.t("approve.do")))
            self.assertIn(self.t("standing.current"), page.text())
            self.go(page, "approve/compare/approved")
            page.wait(f"document.querySelector('.care-answer').innerText.includes({json.dumps(self.t('compare.same'))})")
            self.assertNotIn(self.t("compare.unread", count=1), page.text())
            self.fine(page)
            self.write("help/more.md", "# More\n\nNobody has read this page.\n")
            self.audit(code=None)
            later = self.told("approve.freeze", reason="")["baseline"]["id"]
            self.go(page, f"approve/compare/{later}")
            page.wait(f"document.querySelector('.care-answer').innerText.includes({json.dumps(self.t('compare.same'))})")
            self.assertIn(self.t("compare.unread", count=1), page.text())
            self.fine(page)
            self.go(page, "approve/back")
            page.fill(".content textarea", "Too early")
            before = self.events()
            page.click("button.primary", self.t("back.do"))
            page.wait("!!document.querySelector('dialog')")
            self.assertIn(self.t("back.undo"), page.text("dialog"))
            page.click("dialog button", self.t("cancel"))
            page.wait("!document.querySelector('dialog')")
            self.assertEqual(self.events(), before, "nothing happens without the answer")
            page.click("button.primary", self.t("back.do"))
            self.turned(page, lambda: page.click("dialog button.primary", self.t("back.do")))
            self.assertEqual(self.events()[0][2:4], ("rollback", "Too early"))
            self.fine(page)

    def test_an_exchange_file_reaches_another_computer(self):
        """The page says what to do there. Each step is done here, with a folder that has nothing but the project file."""
        self.audit(code=0)
        there = self.saves / "there"
        there.mkdir()
        shutil.copyfile(self.config, there / "project.toml")
        other = self.known(there / "project.toml")
        with Browser(width=400) as page:
            self.go(page, "care")
            self.assertIn(self.t("exchange.about"), page.text())
            self.turned(page, lambda: page.click("button", self.t("exchange.open")))
            self.assertIn(self.t("exchange.which"), page.text())
            page.fill(".content .field input", str(self.saves))
            page.click("button.primary", self.t("exchange.do"))
            page.wait(f"document.body.innerText.includes({json.dumps(self.t('exchange.done'))})", 60)
            for n in (1, 2, 3, 4):
                self.assertIn(self.t(f"exchange.there.{n}"), page.text())
            self.fine(page)
            file = next(self.saves.glob("*.zip"))
            self.assertIn(file.name, page.text())
            page.open(self.address(f"/project/{other}/care"))
            page.click("button", self.t("begin"))
            page.click("dialog button.primary", self.t("begin.do"))
            page.wait(f"document.body.innerText.includes({json.dumps(self.t('begin.done'))})", 60)
            own = json.loads((WEB / "texts/start.en.json").read_text(encoding="utf-8"))
            page.open(self.address(f"/import/{other}"))
            page.fill("#page .path input", str(file))
            page.click("#page button", own["start.import.look"])
            page.wait("!!document.querySelector('#page [aria-live=polite] .card')", 60)
            seen = page.text("#page [aria-live=polite]")
            self.assertIn(own["start.import.exchange"], seen)
            self.assertNotIn(own["start.import.trust"], seen)
            page.click("#page button", own["start.import.run"])
            page.wait(f"document.querySelector('#page').innerText.includes({json.dumps(own['start.import.exchange.done'])})", 60)
            self.assertEqual(page.errors, [])
        ours, theirs = (self.result("review", "search", x, "--limit", "0", code=None)["counts"] for x in (self.config, there / "project.toml"))
        self.assertEqual(ours, theirs)

    def test_a_backup_says_if_nobody_looked_where_it_lies(self):
        config, *_ = self.apart()
        with Browser(width=400) as page:
            for number, (readable, language) in enumerate(((True, "en"), (False, "en"), (False, "ar"))):
                with self.subTest(readable=readable, language=language):
                    if not readable:
                        self.home.permissions(config).write_text("damaged", encoding="utf-8")
                    self.home.set(language=language)
                    page.open("about:blank")
                    self.go(page, "care/backup")
                    page.fill(".content .field input", str(self.saves))
                    page.js(f"(() => {{ const x = [...document.querySelectorAll('.content .field input')].at(-1); x.value = 'copy-{number}'; x.dispatchEvent(new Event('input', {{ bubbles: true }})); }})()")
                    page.click("button.primary", texts(language)["approve.backup.do"])
                    page.wait(f"document.body.innerText.includes({json.dumps(texts(language)['approve.backup.done'])})", 60)
                    for key in ("approve.backup.unlooked", "approve.backup.unlooked.about"):
                        self.assertEqual(texts(language)[key] in page.text(), not readable)
                    self.fine(page)

    def test_a_backup_is_made_tried_and_used(self):
        self.audit(code=0)
        with Browser(width=400) as page:
            self.go(page, "care/backup")
            page.fill(".content .field input", "saves")
            page.click("button.primary", self.t("backup.do"))
            page.wait(f"document.body.innerText.includes({json.dumps(self.t('said.path'))})")
            page.fill(".content .field input", str(self.saves))
            page.click("button.primary", self.t("backup.do"))
            page.wait(f"document.body.innerText.includes({json.dumps(self.t('backup.done'))})", 60)
            self.fine(page)
            copy = next(self.saves.iterdir())
            self.told("approve.freeze", reason="Later")
            self.go(page, "care")
            self.assertIn(self.t("since.backup", count=1), page.text())
            self.go(page, "care/restore")
            self.assertEqual(page.js("document.querySelector('.content .field input').value"), str(copy))
            page.click("button", self.t("look.do"))
            page.wait("document.querySelectorAll('.care-step').length === 2", 60)
            self.fine(page)
            page.click("button", self.t("trial.do"))
            page.wait("document.querySelectorAll('.care-step').length === 3", 60)
            self.fine(page)
            later = self.t("use.later", time="|").split("|")  # Whoever restores has to know that the last work is gone.
            for part in later:
                self.assertIn(part, page.text())
            before = self.events()
            page.click("button", self.t("use.do"))
            page.wait("!!document.querySelector('dialog')")
            for words in (self.t("use.lost", count=1), self.t("use.kept"), ".kazproof-before-restore-"):
                self.assertIn(words, page.text("dialog"))
            page.press("Escape")
            page.wait("!document.querySelector('dialog')")
            self.assertEqual(self.events(), before)
            page.click("button", self.t("use.do"))
            self.turned(page, lambda: page.click("dialog button.primary", self.t("use.do")))
            page.wait(f"document.body.innerText.includes({json.dumps(self.t('use.again'))})")
            self.assertEqual(self.events(), before[1:])
            self.go(page, "care/clean")
            page.click("button", self.t("swap"))  # What was replaced can come back.
            page.wait("!!document.querySelector('dialog')")
            self.assertIn(self.t("swap.undo"), page.text("dialog"))
            page.click("dialog button", self.t("cancel"))
            page.wait("!document.querySelector('dialog')")
            self.assertEqual(self.events(), before[1:])
            page.click("button", self.t("swap"))
            self.turned(page, lambda: page.click("dialog button.primary", self.t("swap.do")))
            self.assertEqual(self.events(), before)
            self.go(page, "care/clean")
            replaced, = self.look("care.about")["needless"]
            page.js("document.querySelector('.content input[type=checkbox]').click()")
            page.click("button.primary", self.t("clean.do"))
            page.wait("!!document.querySelector('dialog')")
            self.assertIn(self.t("clean.undo"), page.text("dialog"))
            self.assertTrue((self.base / replaced["name"]).is_dir())
            self.turned(page, lambda: page.click("dialog button.primary", self.t("clean.do")))
            self.assertFalse((self.base / replaced["name"]).exists())
            self.fine(page)

    def test_a_folder_can_be_chosen_in_the_dialog(self):
        """The dialog belongs to the area `start`. Without it the field takes a path, and no button promises more."""
        with Browser() as page:
            self.go(page, "care/backup")
            button = f"[...document.querySelectorAll('.content button')].some(b => b.textContent === {json.dumps(self.t('folder.pick'))})"
            self.assertEqual(page.js(button), (WEB / "picker.js").is_file())
            if not page.js(button):
                return
            page.fill(".content .field input", str(self.saves))
            for answer, then in (("foot button:not(.primary)", str(self.saves)), ("foot button.primary", str(self.saves / "inner"))):
                page.click(".content button", self.t("folder.pick"))
                page.wait("!!document.querySelector('dialog.picker button.primary:not(:disabled)')")
                (self.saves / "inner").mkdir(exist_ok=True)
                page.fill("dialog.picker input", str(self.saves / "inner"))
                page.click(f"dialog.picker .{answer}")
                page.wait("!document.querySelector('dialog')")
                self.assertEqual(page.js("document.querySelector('.content .field input').value"), then)
            self.fine(page)

    def test_a_person_with_a_damaged_project_lands_here(self):
        self.ruin()
        with Browser() as page:
            self.go(page, "care")
            self.assertIn(self.t("form.damaged"), page.text())
            self.assertIn(self.t("safe.keep"), page.text())
            self.fine(page)
            self.go(page, "approve")
            self.turned(page, lambda: page.click("button.primary", self.t("care.open")))
            page.click("button", self.t("anew"))
            page.wait("!!document.querySelector('dialog')")
            self.turned(page, lambda: page.click("dialog button.primary", self.t("anew.do")))
            self.assertIn(self.t("form.ready"), page.text())
            self.assertTrue((self.base / ".kazproof-before-restore-1").is_dir())
            self.fine(page)

    def test_what_is_needed_is_not_offered_for_removal(self):
        """Without present data nothing took the place of the former one, and the program refuses to remove it."""
        self.told("care.restore", backup=str(self.saved()))
        kept, broken = ".kazproof-before-restore-1", self.state.with_name("broken")
        ticks = "document.querySelectorAll('.content input[type=checkbox]').length"
        with Browser() as page:
            for language in ("en", "ar"):
                self.ask("person.set", language=language)
                self.words = texts(language)
                page.open("about:blank")
                self.go(page, "care/clean")
                self.assertEqual((page.js(ticks), self.t("needless.former.cost") in page.text()), (1, True))
                for ruin in (lambda: recovery._patient_move(self.state, broken), lambda: (shutil.copytree(broken, self.state), self.ruin())):
                    ruin()
                    page.open("about:blank")
                    self.go(page, "care/clean")
                    self.assertIn(kept, page.text(".content"))
                    self.assertEqual((page.js(ticks), self.t("needless.former.cost") in page.text(), self.t("clean.do") in page.text(".content .foot")), (0, False, False))
                    self.assertIn(self.t("needless.former.needed"), page.text())
                    self.assertIn(self.t("swap"), page.text())
                    self.fine(page)
                recovery._patient_move(self.state, self.saves / f"ruined-{language}")
                recovery._patient_move(broken, self.state)

    def test_former_data_comes_back_where_no_present_data_is(self):
        """Nothing is kept beside it then, and the page named an empty name."""
        self.told("care.restore", backup=str(self.saved()))
        kept = self.base / ".kazproof-before-restore-1"
        with Browser() as page:
            for language in ("en", "ar"):
                self.ask("person.set", language=language)
                self.words = texts(language)
                recovery._patient_move(self.state, kept if not kept.exists() else self.saves / "away")
                page.open("about:blank")
                self.go(page, "care/clean")
                page.click(".content button", self.t("swap"))
                page.wait("!!document.querySelector('dialog')")
                self.assertIn(self.t("swap.alone"), page.text("dialog"))
                self.assertNotIn(self.t("swap.what"), page.text("dialog"))
                page.click("dialog button.primary", self.t("swap.do"))
                page.wait("document.querySelector('#said').innerText.trim()")
                self.assertIn(self.t("swap.back"), page.text("#said"))
                self.assertTrue(self.state.is_dir())
                self.fine(page)

    def test_damage_names_the_smallest_step_and_repairs_it(self):
        self.audit(code=0)
        self.told("care.backup", folder=str(self.saves), name="copy")
        next(p for p in (self.state / "blobs").rglob("*") if p.is_file()).write_bytes(b"altered")
        with Browser() as page:
            self.go(page, "care")
            self.assertEqual(page.text(".content button.primary"), self.t("backup.do"))
            page.click("button", self.t("check.do"))
            page.wait("!!document.querySelector('.care-way')")
            self.assertIn(self.t("form.altered"), page.text())
            self.assertEqual(page.text(".content button.primary"), self.t("repair.do"))
            self.fine(page)
            page.click("button.primary", self.t("repair.do"))
            page.wait(f"document.body.innerText.includes({json.dumps(self.t('check.ok'))})")
            self.assertIn(self.t("form.ready"), page.text())
            self.assertEqual(page.text(".content button.primary"), self.t("backup.do"))
            self.fine(page)

    def test_an_older_project_is_converted_after_a_question(self):
        Formats.old(self, 3)
        with Browser() as page:
            self.go(page, "care")
            page.click("button.primary", self.t("upgrade.do"))
            page.wait("!!document.querySelector('dialog')")
            self.assertIn("backups/before-format-4", page.text("dialog"))
            page.click("dialog button", self.t("cancel"))
            page.wait("!document.querySelector('dialog')")
            self.assertEqual(self.look("care.about")["condition"], "older")
            page.click("button.primary", self.t("upgrade.do"))
            self.turned(page, lambda: page.click("dialog button.primary", self.t("upgrade.do")))
            self.assertEqual(self.look("care.about")["condition"], "ready")
            self.fine(page)

    def test_every_place_in_both_languages_and_looks(self):
        self.audit(code=0)
        ident = self.told("approve.freeze", reason="Before the release")["baseline"]["id"]
        self.told("care.backup", folder=str(self.saves), name="copy")
        self.told("care.restore", backup=str(self.saves / "copy"))
        run = self.look("care.runs")["runs"][0]["id"]
        places = ("approve", "approve/freeze", f"approve/state/{ident}", "approve/state/none", "approve/compare", "care", "care/backup", "care/look", "care/restore", "care/clean", "care/history", "care/history/3", "care/runs", f"care/runs/{run}")
        for language, look, width in (("ar", "dark", 400), ("en", "light", 1280), ("ar", "light", 1280)):
            self.home.set(language=language, look=look)
            with Browser(width=width) as page:
                for place in places:
                    with self.subTest(place=place, language=language, width=width):
                        self.go(page, place)
                        self.fine(page)
                        self.assertEqual(page.js("document.documentElement.dir"), "rtl" if language == "ar" else "ltr")
                        if language == "ar":
                            self.assertRegex(page.text("h1"), "[\u0600-\u06ff]")
                        if place in ("approve", "care/history", "care/runs"):  # A date keeps its order between Arabic words.
                            self.assertRegex(page.text(".content"), "\u2066\\d{4}-\\d\\d-\\d\\d")
                        if place in ("approve", "care/runs"):  # The history quotes reasons, which can name a day of their own.
                            self.assertNotRegex(page.text(".content"), "(?<![\u2066\\d-])\\d{4}-\\d\\d-\\d\\d")

    def test_work_that_stored_nothing_is_not_told_as_a_list(self):
        self.audit(code=0)
        with closing(Store.open(load_project(self.config).state)) as store:
            store.start_run("compare", "a" * 64, owner="kim").finish("completed")
        runs = [(x["id"], bool(self.look("care.run", id=x["id"])["changes"])) for x in self.look("care.runs")["runs"]]
        self.assertEqual({some for _, some in runs}, {True, False})
        for language in ("en", "ar"):
            self.home.set(language=language)
            about, none = (json.loads((WEB / f"texts/approve.{language}.json").read_text(encoding="utf-8"))[f"approve.run.changes.{x}"] for x in ("about", "none"))
            with Browser(width=400) as page:
                for run, some in (runs[0], next(x for x in runs if x[1])):
                    self.go(page, f"care/runs/{run}")
                    self.assertEqual((about in page.text(), none in page.text()), (some, not some))

    def test_the_way_on_from_other_pages(self):
        """A page that cannot be shown names the place that helps."""
        self.config.unlink()
        with Browser() as page:
            self.go(page, "approve")
            self.assertIn("project.toml", page.text())
            self.turned(page, lambda: page.click("button", json.loads((WEB / "texts/app.en.json").read_text(encoding="utf-8"))["app.care"]))
            self.assertIn(self.t("file"), page.text())
            self.assertIn("project.toml", page.text())


if __name__ == "__main__":
    unittest.main()
