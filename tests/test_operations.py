"""What an operator meets: damage, a backup, another computer, rights that end and days that pass."""
from __future__ import annotations

from dataclasses import replace
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
import threading
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests")]

from kazproof.domain.errors import Conflict
from kazproof.project import load_project
from kazproof.storage import database
from kazproof.storage.store import Store
from support import reference
from support.project import ProjectCase

LISTS = ("snapshot", "baseline")


class OperatedCase(ProjectCase):
    """The example for teams, evaluated and frozen."""

    def setUp(self):
        super().setUp()
        self.root = reference.copy(self.base / "team", "team")
        self.config = self.root / "project.toml"
        for command in ("init", "snapshot", "extract"):
            self.cli(command, self.config)
        self.cli("claims", self.config, self.root / "claims.toml")
        self.cli("audit", self.config, code=3)
        self.cli("baseline", "freeze", self.config, "--reason", "Before the exercise")
        self.state = self.root / ".kazproof"

    def problems(self) -> list[str]:
        return self.run_json("workspace", "check", self.config, code=None)["result"]["problems"]

    def sql(self, *statements: tuple[str, tuple]) -> None:
        db = sqlite3.connect(self.state / "kazproof.sqlite3")
        try:
            db.execute("DROP TRIGGER IF EXISTS revision_update")
            for statement, values in statements:
                self.assertGreater(db.execute(statement, values).rowcount, 0, statement)
            db.commit()
        finally:
            db.close()

    def rows(self, query: str) -> list[tuple]:
        db = sqlite3.connect(self.state / "kazproof.sqlite3")
        try:
            return db.execute(query).fetchall()
        finally:
            db.close()


class DamageTests(OperatedCase):
    """The check names every damaged part, and all of them at once."""

    def test_every_file_that_is_altered_emptied_or_missing(self):
        files = sorted(p for p in (self.state / "blobs").rglob("*") if p.is_file())
        self.assertGreater(len(files), 8)
        for path in files:
            data, name = path.read_bytes(), path.parent.name + path.name
            for harm in (data + b"x", b"" if data else b"0", None):
                with self.subTest(name, size=None if harm is None else len(harm)):
                    path.unlink() if harm is None else path.write_bytes(harm)
                    found = self.problems()
                    path.write_bytes(data)
                    self.assertEqual([p for p in found if name in p], [f"missing content {name}" if harm is None else f"content {name} was altered on disk"])
        self.assertEqual(self.problems(), [])

    def test_everything_at_once(self):
        files = sorted(p for p in (self.state / "blobs").rglob("*") if p.is_file())
        for path in files[1:]:
            path.write_bytes(b"other")
        files[0].unlink()
        found = self.problems()
        self.assertEqual([p.split()[1] for p in found if p.endswith("altered on disk")], [p.parent.name + p.name for p in files[1:]])
        self.assertIn("more content can be missing, because what names it is damaged", found)

    def test_every_kind_of_record(self):
        kinds = self.rows("SELECT kind, min(id) FROM identity GROUP BY kind")
        self.assertGreater(len(kinds), 8)
        for kind, ident in kinds:
            (body,), = self.rows(f"SELECT body FROM revision WHERE id='{ident}' AND rev=1")
            for harm in (body[:-1], body.replace(ident, ident + "x"), "{}"):
                with self.subTest(kind, harm=harm[-20:]):
                    self.sql(("UPDATE revision SET body=? WHERE id=? AND rev=1", (harm, ident)))
                    found = self.problems()
                    self.sql(("UPDATE revision SET body=? WHERE id=? AND rev=1", (body, ident)))
                    self.assertTrue(any(f"{ident}@1" in p for p in found), found)
                    self.assertIn("the indexes were not checked, because records are damaged", found)
        self.assertEqual(self.problems(), [])

    def test_every_page_of_the_database(self):
        path = self.state / "kazproof.sqlite3"
        whole, (size,) = path.read_bytes(), self.rows("PRAGMA page_size")[0]
        asked = (("statements",), ("next",), ("report",), ("runs",))
        answers = lambda: [self.cli(*command, self.config, code=None) for command in asked]  # noqa: E731
        good, unnoticed = answers(), []
        for number in range(len(whole) // size):
            path.write_bytes(whole[:number * size] + bytes(size) + whole[(number + 1) * size:])
            with self.subTest(page=number + 1):
                told = self.cli("workspace", "check", self.config, code=(0, 1, 2)) + self.stderr
                if "Problems    0" not in told:
                    self.assertRegex(told, "damaged|differs|database|restore a backup")
                else:
                    unnoticed.append(number + 1)
                    self.assertEqual(answers(), good)
        self.assertLess(len(unnoticed), 4)  # Pages without any content.
        path.write_bytes(whole)
        self.assertEqual(self.problems(), [])

    def test_a_run_whose_result_is_damaged(self):
        ident, stats = self.rows("SELECT id, stats FROM run WHERE operation='audit'")[0]
        self.sql(("UPDATE run SET stats=? WHERE id=?", (stats[:-4], ident)))
        self.assertEqual(self.problems(), [f"{ident} is damaged, restore a backup"])

    def test_a_database_that_is_damaged_in_one_part(self):
        """The rest is still checked, and nobody is told that this program failed."""
        path, [(size,)] = self.state / "kazproof.sqlite3", self.rows("PRAGMA page_size")
        [(root,)] = self.rows("SELECT rootpage FROM sqlite_master WHERE name='event' AND type='table'")
        with path.open("r+b") as file:
            file.seek((root - 1) * size)
            file.write(b"\xff" * size)
        min(p for p in (self.state / "blobs").rglob("*") if p.is_file()).write_bytes(b"other")
        found = self.problems()
        self.assertIn(database.DAMAGED, found)
        self.assertTrue([x for x in found if x != database.DAMAGED and "content" in x], found)
        self.cli("audit", self.config, code=2)
        self.assertIn("kazproof workspace check, or restore a backup", self.stderr)

    def test_a_check_sees_one_state_while_another_process_writes(self):
        derived, writers, failed = Store._derived, [], []

        def write():
            try:
                with Store.open(self.state, wait=0.1) as other, other.change("note", actor="rita", reason="Meanwhile") as change:
                    source = next(iter(other.heads("source")))
                    change.put(replace(source, rev=source.rev + 1))
            except Exception as error:
                failed.append(error)

        def between(store):
            found = derived(store)
            writers.append(threading.Thread(target=write))
            writers[0].start()
            writers[0].join(1.5)
            return found

        with patch.object(Store, "_derived", between):
            self.assertEqual(self.problems(), [])
        writers[0].join(30)
        self.assertEqual((failed, self.rows("SELECT reason FROM event ORDER BY seq DESC LIMIT 1")), ([], [("Meanwhile",)]))
        self.assertEqual(self.problems(), [])

    def test_a_database_that_cannot_be_written(self):
        path = self.state / "kazproof.sqlite3"
        path.chmod(0o444)
        try:
            if os.access(path, os.W_OK):
                self.skipTest("this account may write everything")
            self.cli("review", "triage", self.config, *self.wrong(), "--status", "deferred", "--reason", "Later", "--actor", "rita", code=2)
            self.assertIn("read-only", self.stderr)
            self.cli("next", self.config)
        finally:
            path.chmod(0o644)

    def test_indexes_can_be_written_again(self):
        for table, statement in {"head": "DELETE FROM head WHERE kind='claim'", "reference": "DELETE FROM reference WHERE role='claim'", "lookup": "DELETE FROM lookup"}.items():
            with self.subTest(table):
                self.sql((statement, ()))
                self.assertEqual(self.problems(), [f"the {table} index differs from history, run kazproof workspace rebuild"])
                self.assertIn("Wrote the indexes of", self.cli("workspace", "rebuild", self.config))
                self.assertEqual(self.problems(), [])
        self.assertIn("No change", self.cli("watch", self.config))

    def test_indexes_of_a_damaged_history_are_left_alone(self):
        self.sql(("UPDATE revision SET body='{}' WHERE id=(SELECT min(id) FROM identity WHERE kind='claim')", ()), ("DELETE FROM lookup", ()))
        self.cli("workspace", "rebuild", self.config, code=2)
        self.assertIn("restore a backup", self.stderr)
        self.assertEqual(self.rows("SELECT count(*) FROM lookup"), [(0,)])

    def test_one_damaged_file_comes_back_from_a_backup(self):
        self.cli("workspace", "backup", self.config, self.base / "saved")
        self.cli("review", "triage", self.config, *self.wrong(), "--status", "deferred", "--reason", "After the backup", "--actor", "rita")
        path = min(p for p in (self.state / "blobs").rglob("*") if p.is_file())
        path.write_bytes(b"other")
        self.assertEqual(len(self.problems()), 1 if not self.lists(path) else 2)
        shutil.copyfile(self.base / "saved" / path.relative_to(self.state), path)
        self.assertEqual(self.problems(), [])

    def test_a_history_goes_on_from_a_saved_copy(self):
        saved = self.base / "saved"
        self.cli("workspace", "backup", self.config, saved)
        self.cli("workspace", "check", self.config, "--saved", saved)
        shutil.copytree(self.state, self.base / "before")
        self.cli("review", "triage", self.config, *self.wrong(), "--status", "deferred", "--reason", "After the backup", "--actor", "rita")
        self.cli("workspace", "check", self.config, "--saved", saved)
        later = self.base / "later"
        self.cli("workspace", "backup", self.config, later)
        # Somebody puts the older state back. It is sound in itself, so only the copy can tell.
        shutil.rmtree(self.state)
        shutil.copytree(self.base / "before", self.state)
        self.assertEqual(self.problems(), [])
        self.assertRegex(self.cli("workspace", "check", self.config, "--saved", later, code=1), r"the saved copy ends with event \d+, this history already with event \d+")
        # The same number of events, and other content.
        self.cli("review", "triage", self.config, *self.wrong(), "--status", "deferred", "--reason", "Something else", "--actor", "rita")
        self.assertRegex(self.cli("workspace", "check", self.config, "--saved", later, code=1), r"event \d+ is another one than in the saved copy")

    def test_only_a_copy_of_this_project_can_be_compared(self):
        self.cli("workspace", "check", self.config, "--saved", self.base, code=2)
        self.assertIn("backup.json is missing", self.stderr)
        other = reference.copy(self.base / "other")
        self.cli("init", other / "project.toml")
        self.cli("workspace", "backup", other / "project.toml", self.base / "foreign")
        self.cli("workspace", "check", self.config, "--saved", self.base / "foreign", code=2)
        self.assertIn("belongs to project sample-help", self.stderr)

    def lists(self, path: Path) -> bool:
        name = path.parent.name + path.name
        return any(name in body for kind in LISTS for (body,) in self.rows(f"SELECT v.body FROM revision v JOIN identity i ON i.id=v.id WHERE i.kind='{kind}'"))

    def wrong(self) -> list[str]:
        return [row[0] for row in self.rows("SELECT id FROM identity WHERE kind='finding'")]


class RunTests(ProjectCase):
    """A run that is under way is never taken over, and one that was ended goes on at once."""

    def setUp(self):
        super().setUp()
        self.config = reference.copy(self.base / "one", "journey") / "project.toml"
        self.cli("init", self.config)
        self.state = load_project(self.config).state

    def test_a_run_of_another_window(self):
        with Store.open(self.state) as first, Store.open(self.state, wait=0.1) as second:
            run = first.start_run("audit", "a" * 64, owner="kim")
            with self.assertRaisesRegex(Conflict, "audit is already running in another window"):
                second.start_run("audit", "a" * 64, owner="kim")
            second.start_run("compare", "a" * 64, owner="kim").finish("completed")  # Other work is not kept waiting.
            run.advance(3)
            run.finish("completed")
            again = second.start_run("audit", "a" * 64, owner="kim")
            self.assertNotEqual(again.id, run.id)

    def test_the_second_one_waits_for_the_end_of_the_first(self):
        found = []

        def second() -> None:
            with Store.open(self.state, wait=30) as store:
                found.append(store.start_run("audit", "a" * 64, owner="kim").attempt)
        with Store.open(self.state) as first:
            run = first.start_run("audit", "a" * 64, owner="kim")
            thread = threading.Thread(target=second)
            thread.start()
            thread.join(0.4)
            self.assertEqual(found, [])
            run.finish("completed")
            thread.join(30)
        self.assertEqual(found, [1])

    def test_a_window_that_was_closed(self):
        with Store.open(self.state) as first:
            run = first.start_run("audit", "a" * 64, owner="kim")
            run.advance(3)
        with Store.open(self.state, wait=0.1) as second:
            again = second.start_run("audit", "a" * 64, owner="kim")
            self.assertEqual((again.id, again.cursor), (run.id, 3))

    def test_a_program_that_was_killed(self):
        code = "import sys, time\nfrom pathlib import Path\nfrom kazproof.storage.store import Store\nstore = Store.open(Path(sys.argv[1]))\nstore.start_run('audit', 'a' * 64, owner='kim').advance(3)\nprint('ready', flush=True)\ntime.sleep(60)"
        process = subprocess.Popen([sys.executable, "-B", "-c", code, str(self.state)], stdout=subprocess.PIPE, env={**os.environ, "PYTHONPATH": str(ROOT / "src")})
        try:
            self.assertEqual(process.stdout.readline().strip(), b"ready")
            self.cli("audit", self.config, "--actor", "kim", code=2)
            self.assertIn("is already running in another window", self.stderr)
        finally:
            process.kill()
            process.communicate()
        with Store.open(self.state, wait=1) as store:
            self.assertEqual(store.start_run("audit", "a" * 64, owner="kim").cursor, 3)

    def test_a_trial_runs_beside_it(self):
        self.cli("audit", self.config, code=None)
        with Store.open(self.state) as first:
            first.start_run("impact", "a" * 64, owner="kim")
            first.start_run("watch", "a" * 64, owner="kim")
            first.start_run("audit", "a" * 64, owner="kim")
            self.cli("impact", self.config, code=None)
            self.assertNotIn("already running", self.stderr)


class ProcessTests(ProjectCase):
    """Commands as an operator and a scheduler start them, each in its own process."""

    def start(self, *args: object) -> subprocess.Popen:
        return subprocess.Popen([sys.executable, "-B", "-m", "kazproof", *map(str, args)], stdout=subprocess.PIPE, stderr=subprocess.PIPE, env={**os.environ, "PYTHONPATH": str(ROOT / "src"), "PYTHONUTF8": "1"})

    def test_commands_that_start_at_the_same_moment(self):
        roots = [reference.copy(self.base / name, "journey") for name in ("one", "other")]
        for root in roots:
            self.cli("init", root / "project.toml")
        config = roots[0] / "project.toml"
        running = [self.start(*x) for x in (("audit", config), ("watch", config), ("compare", config), ("audit", config), ("snapshot", config))]
        for process in running:
            _, told = process.communicate(timeout=120)
            if process.returncode not in (0, 1, 3):  # A slow computer may not end the first one while the other one waits.
                self.assertEqual((process.returncode, "is already running in another window" in told.decode("utf-8")), (2, True), told.decode("utf-8"))
        for command in ("snapshot", "compare", "audit"):
            self.cli(command, roots[1] / "project.toml", code=None)
        answers = [self.run_json("watch", root / "project.toml", code=None)["result"]["standing"] for root in roots]
        self.assertEqual(*answers)
        self.assertEqual(self.run_json("workspace", "check", config)["result"]["problems"], [])

    def test_an_output_that_ends_early(self):
        config = reference.copy(self.base / "one", "journey") / "project.toml"
        self.cli("init", config)
        self.cli("compare", config, code=1)
        for args in (("statements", config), ("statements", config, "--json"), ("audit", config), ("verify", ROOT / "examples" / "retention")):
            with self.subTest(args[0], more=args[2:]):
                process = self.start(*args)
                process.stdout.close()
                told = process.stderr.read().decode("utf-8")
                process.stderr.close()
                self.assertEqual((process.wait(60), told.count("\n")), (2, 1), told)
                self.assertIn("could not be written completely", told)
        self.assertEqual(self.run_json("watch", config, code=None)["result"]["standing"]["findings"], {"open": 1})  # What the command did is there.


if __name__ == "__main__":
    unittest.main()
