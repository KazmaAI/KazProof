"""What an operator meets: damage, a backup, another computer, rights that end and days that pass."""
from __future__ import annotations

from pathlib import Path
import shutil
import sqlite3
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests")]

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

    def lists(self, path: Path) -> bool:
        name = path.parent.name + path.name
        return any(name in body for kind in LISTS for (body,) in self.rows(f"SELECT v.body FROM revision v JOIN identity i ON i.id=v.id WHERE i.kind='{kind}'"))

    def wrong(self) -> list[str]:
        return [row[0] for row in self.rows("SELECT id FROM identity WHERE kind='finding'")]


if __name__ == "__main__":
    unittest.main()
