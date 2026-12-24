"""Durability of the local workspace: atomic writes, history, recovery and migration."""
from __future__ import annotations

from contextlib import closing
import json
import os
from pathlib import Path
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests")]

from kazproof.domain.errors import Conflict, IntegrityError, InvalidInput, NotFound
from kazproof.domain.wire import digest_bytes
from kazproof.storage import database
from kazproof.storage.blobs import BlobStore, write_atomic
from kazproof.storage.recovery import backup, looked_at, restore
from kazproof.storage.store import Store
from support.records import PROJECT, Clock, claim, occurrence, source


class Workspace(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name).resolve()
        self.root = self.base / "حالة" / "state"
        self.root.parent.mkdir()
        self.clock = Clock()
        self.store = Store.create(self.root, PROJECT, actor="tester", clock=self.clock)
        self.addCleanup(lambda: self.store.close())

    def seed(self):
        with self.store.change("seed", actor="tester") as change:
            change.save(source())
            change.save(claim())
            change.save(occurrence())


class BlobTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.blobs = BlobStore(Path(temp.name) / "blobs")

    def test_same_bytes_are_stored_once_and_verified(self):
        first = self.blobs.put("نص".encode())
        self.assertEqual(first, self.blobs.put("نص".encode()))
        self.assertEqual(self.blobs.get(first).decode(), "نص")
        self.assertEqual(list(self.blobs), [first])
        self.assertFalse(self.blobs.problems())
        path = self.blobs.path(first)
        os.chmod(path, 0o600)
        path.write_bytes(b"tampered")
        with self.assertRaises(IntegrityError):
            self.blobs.get(first)
        self.assertEqual(len(self.blobs.problems()), 1)
        with self.assertRaises(NotFound):
            self.blobs.get("0" * 64)
        with self.assertRaises(InvalidInput):
            self.blobs.path("../../etc/passwd")

    def test_a_file_that_another_program_reads_right_now(self):
        path = self.blobs.path(self.blobs.put(b"content"))
        path.write_bytes(b"damaged")
        reader = path.open("rb")
        timer = threading.Timer(0.15, reader.close)
        timer.start()
        self.addCleanup(timer.join)
        self.assertEqual(self.blobs.get(self.blobs.put(b"content")), b"content")

    def test_a_file_that_is_being_replaced(self):
        digest, read, refused = self.blobs.put(b"content"), Path.read_bytes, []

        def late(path: Path) -> bytes:
            if len(refused) < 2:
                refused.append(path)
                raise PermissionError(13, "Permission denied", str(path))
            return read(path)
        for action in (lambda: self.blobs.get(digest), lambda: self.blobs.put(b"content")):
            refused.clear()
            with patch.object(Path, "read_bytes", late):
                self.assertIn(action(), (b"content", digest))
            self.assertEqual(len(refused), 2)

    def test_a_file_that_stays_open_is_named(self):
        with patch("kazproof.storage.blobs.os.replace", side_effect=PermissionError(13, "Access is denied", ".tmp-1", None, "report.xlsx")) as tried, patch("kazproof.storage.blobs.time.sleep"):
            with self.assertRaises(PermissionError) as caught:
                write_atomic(self.blobs.root / "report.xlsx", b"content")
        self.assertEqual((Path(caught.exception.filename).name, caught.exception.strerror, tried.call_count), ("report.xlsx", "Access is denied", 6))
        self.assertFalse([p for p in self.blobs.root.rglob("*") if p.is_file()])

    def test_failed_write_leaves_no_partial_content(self):
        with patch("kazproof.storage.blobs.os.replace", side_effect=OSError("disk full")):
            with self.assertRaises(OSError):
                self.blobs.put(b"content")
        self.assertEqual(list(self.blobs), [])
        self.assertFalse([p for p in self.blobs.root.rglob("*") if p.is_file()])


class TogetherTests(Workspace):
    """A step with several parts, and trials within it."""

    def setUp(self):
        super().setUp()
        self.seed()
        self.text = "In the step".encode()

    def state(self) -> tuple[object, ...]:
        return self.store.last_event(), self.store.get("claim:retention"), self.store.runs(), sorted(self.store.blobs)

    def step(self) -> None:
        self.store.blobs.put(self.text)
        with self.store.change("one", actor="tester") as change:
            change.save(claim(text="First part."))
        self.store.start_run("audit", "a" * 64, owner="tester").finish("completed", {})
        with self.store.change("two", actor="tester") as change:
            change.save(claim(text="Second part."))

    def test_all_parts_are_stored_at_the_end(self):
        with self.store.together():
            self.step()
            self.assertEqual(self.store.get("claim:retention").text, "Second part.")
            with Store.open(self.root, readonly=True) as other:
                self.assertEqual(other.get("claim:retention").rev, 1, "nobody else sees a part")
            self.assertEqual(list(BlobStore(self.root / "blobs")), [])
        self.assertEqual([c.text for c in self.store.history("claim:retention")][1:], ["First part.", "Second part."])
        self.assertEqual([x.status for x in self.store.runs()], ["completed"])
        self.assertEqual([self.store.blobs.get(d) for d in self.store.blobs], [self.text])
        self.assertFalse(self.store.problems())

    def test_a_refusal_or_an_interruption_leaves_nothing(self):
        before = self.state()
        for error in (InvalidInput("refused"), KeyboardInterrupt(), OSError("disk full")):
            with self.assertRaises(type(error)), self.store.together():
                self.step()
                raise error
            self.assertEqual(self.state(), before)
        self.step()
        self.assertEqual(self.store.get("claim:retention").text, "Second part.")

    def test_content_that_cannot_be_written_stops_the_whole_step(self):
        before = self.state()
        with patch("kazproof.storage.blobs.os.replace", side_effect=OSError("disk full")), self.assertRaises(OSError), self.store.together():
            self.step()
        self.assertEqual(self.state(), before)

    def test_a_trial_within_a_step_is_forgotten_and_the_step_goes_on(self):
        with self.store.together():
            self.step()
            with self.store.preview():
                other = self.store.blobs.put(b"In the trial")
                with self.store.change("trial", actor="tester") as change:
                    change.save(claim(text="Only a trial."))
                self.assertEqual(self.store.blobs.get(self.store.blobs.put(self.text)), self.text)
                self.assertEqual(self.store.get("claim:retention").text, "Only a trial.")
                with self.assertRaises(InvalidInput), self.store.preview():
                    pass
            self.assertEqual(self.store.get("claim:retention").text, "Second part.")
            self.assertFalse(self.store.blobs.has(other))
            with self.store.change("three", actor="tester") as change:
                change.save(claim(text="Third part."))
        self.assertEqual([c.rev for c in self.store.history("claim:retention")], [1, 2, 3, 4])
        self.assertEqual([self.store.blobs.get(d) for d in self.store.blobs], [self.text])
        with self.store.preview():
            self.step()
        self.assertEqual(self.store.get("claim:retention").text, "Third part.")

    def test_steps_do_not_mix_with_changes_or_each_other(self):
        for outer in (self.store.together, self.store.preview, lambda: self.store.change("x", actor="tester")):
            with outer(), self.assertRaises(InvalidInput), self.store.together():
                pass
        with self.store.change("x", actor="tester"), self.assertRaises(InvalidInput), self.store.preview():
            pass

    def test_damaged_content_is_replaced_in_a_step_too(self):
        digest = self.store.blobs.put(self.text)
        path = self.store.blobs.path(digest)
        os.chmod(path, 0o600)
        path.write_bytes(bytes(reversed(self.text)))
        with self.store.together():
            self.assertEqual(self.store.blobs.put(self.text), digest)
            self.assertEqual(self.store.blobs.get(digest), self.text)
        self.assertEqual(path.read_bytes(), self.text)


class StoreTests(Workspace):
    def test_revisions_history_and_references(self):
        self.seed()
        self.assertEqual(self.store.get("claim:retention"), claim())
        with self.store.change("edit", actor="writer", reason="New wording") as change:
            saved = change.save(claim(text="Data is kept for 30 days."))
            self.assertEqual(saved.rev, 2)
        self.assertEqual([c.rev for c in self.store.history("claim:retention")], [1, 2])
        self.assertEqual(self.store.get("claim:retention@1").text, "Retention is 30 days.")
        self.assertEqual(self.store.get("claim:retention").rev, 2)
        self.assertEqual([o.id for o in self.store.referrers("claim:retention", kind="occurrence")], ["occ:help-en"])
        self.assertEqual([c.id for c in self.store.heads("claim")], ["claim:retention"])
        self.assertEqual([e.operation for e in self.store.events()], ["init", "seed", "edit"])
        self.assertFalse(self.store.problems())
        with self.assertRaises(NotFound):
            self.store.get("claim:absent")

    def test_records_are_chosen_by_their_newest_values(self):
        with self.store.change("seed", actor="tester") as change:
            for number, disposition in enumerate(("checkable", "narrative", "example", "checkable")):
                change.save(claim(f"c{number}", disposition=disposition, modality="must" if number else "is"))
        with self.store.change("edit", actor="tester") as change:
            change.save(claim("c0", disposition="narrative"))
        chosen = lambda **fields: [c.id for c in self.store.heads("claim", **fields)]  # noqa: E731
        self.assertEqual(chosen(disposition="checkable"), ["claim:c3"])  # c0 was one before its newest revision.
        self.assertEqual(chosen(disposition=("narrative", "example")), ["claim:c0", "claim:c1", "claim:c2"])
        self.assertEqual(chosen(disposition=("narrative", "example"), modality="must"), ["claim:c1", "claim:c2"])
        self.assertEqual(chosen(disposition="none"), [])
        for fields in ({}, {"disposition": "narrative"}, {"modality": ("must", "is")}):
            self.assertEqual(self.store.ids("claim", **fields), chosen(**fields))
        self.assertEqual(self.store.distinct("claim", "disposition"), ["checkable", "example", "narrative"])
        self.assertEqual(self.store.distinct("claim", "disposition", modality="is"), ["narrative"])
        self.assertEqual(self.store.distinct("claim", "parent"), [])  # Nothing is no value.
        with self.assertRaisesRegex(ValueError, "no field"):
            self.store.ids("claim", **{"text') OR 1=1 --": "x"})
        with self.assertRaisesRegex(ValueError, "no field"):
            self.store.distinct("claim", "text') --")

    def test_references_are_known_without_reading_records(self):
        with self.store.change("seed", actor="tester") as change:
            for item in (source("help"), claim("one"), claim("two")):
                change.save(item)
            for name, path, about in (("a", "z.md", "one"), ("b", "k.md", "two"), ("c", "k.md", "one")):
                change.save(occurrence(name, claim=f"claim:{about}@1", path=path))
        with self.store.change("edit", actor="tester") as change:
            change.save(occurrence("a", claim="claim:two@1", path="z.md"))
        self.assertEqual(self.store.pointing("occurrence", "claim"), [("occ:a", "claim:two"), ("occ:b", "claim:two"), ("occ:c", "claim:one")])  # The former reference of a is history.
        self.assertEqual(self.store.pointing("occurrence", "nothing"), [])
        self.assertEqual(self.store.pointing("claim", "claim"), [])
        self.assertEqual(self.store.by_place(), ["occ:b", "occ:c", "occ:a"])
        self.assertEqual(self.store.by_place(["occ:a", "occ:c", "occ:a"]), ["occ:c", "occ:a"])
        self.assertEqual(self.store.by_place([]), [])
        with self.assertRaisesRegex(NotFound, "occ:lost"):
            self.store.by_place(["occ:a", "occ:lost"])
        with self.store.change("move", actor="tester") as change:
            change.save(occurrence("a", claim="claim:two@1", path="a.md"))
        self.assertEqual(self.store.by_place(), ["occ:b", "occ:c", "occ:a"])  # Where it was first seen
        self.assertEqual([x.id for x in self.store.heads("occurrence", without={"occ:b"})], ["occ:a", "occ:c"])

    def test_repeating_a_change_writes_nothing(self):
        self.seed()
        before = list(self.store.events())
        self.seed()
        self.assertEqual(list(self.store.events()), before)

    def test_broken_change_is_rolled_back_completely(self):
        self.seed()
        events = list(self.store.events())
        with self.assertRaisesRegex(InvalidInput, "claim:absent@1"):
            with self.store.change("bad", actor="tester") as change:
                change.save(claim("other"))
                change.save(occurrence("bad", claim="claim:absent@1"))
        with self.assertRaises(RuntimeError):
            with self.store.change("bad", actor="tester") as change:
                change.save(claim("other"))
                raise RuntimeError("stop")
        with self.assertRaisesRegex(InvalidInput, "project"):
            with self.store.change("bad", actor="tester") as change:
                change.save(claim("other", project="another"))
        with self.assertRaisesRegex(Conflict, "revision"):
            with self.store.change("bad", actor="tester") as change:
                change.put(claim(rev=5, text="skipped"))
        self.assertEqual(list(self.store.events()), events)
        self.assertEqual(len(list(self.store.heads("claim"))), 1)

    def test_finished_change_refuses_more_records(self):
        with self.store.change("one", actor="tester") as change:
            change.save(claim())
        with self.assertRaisesRegex(InvalidInput, "ended"):
            change.save(claim("late"))

    def test_history_cannot_be_rewritten(self):
        self.seed()
        raw = sqlite3.connect(self.root / "kazproof.sqlite3")
        self.addCleanup(raw.close)
        for statement in ("UPDATE revision SET body='{}'", "DELETE FROM revision", "UPDATE event SET actor='x'",
                          "DELETE FROM event", "DELETE FROM identity"):
            with self.subTest(statement=statement), self.assertRaisesRegex(sqlite3.Error, "append only"):
                raw.execute(statement)
        raw.execute("DROP TRIGGER revision_update")
        raw.execute("UPDATE revision SET body=replace(body, '30 days', '14 days') WHERE id='claim:retention'")
        raw.commit()
        self.assertTrue(any("claim:retention@1" in p for p in self.store.problems()))
        with self.assertRaises(IntegrityError):
            self.store.get("claim:retention@1")

    def test_event_chain_detects_edited_actor(self):
        self.seed()
        raw = sqlite3.connect(self.root / "kazproof.sqlite3")
        self.addCleanup(raw.close)
        raw.execute("DROP TRIGGER event_update")
        raw.execute("UPDATE event SET actor='somebody-else' WHERE seq=2")
        raw.commit()
        self.assertTrue(any("event 2" in p for p in self.store.problems()))

    def test_killed_writer_leaves_previous_state(self):
        self.seed()
        script = (
            "import os, sys; sys.path[:0] = sys.argv[2:]\n"
            "from pathlib import Path\n"
            "from kazproof.storage.store import Store\n"
            "from support.records import claim\n"
            "store = Store.open(Path(sys.argv[1]))\n"
            "context = store.change('crash', actor='victim')\n"
            "change = context.__enter__()\n"
            "change.save(claim('half'))\n"
            "store.blobs.put(b'orphan')\n"
            "os._exit(9)\n")
        result = subprocess.run([sys.executable, "-B", "-c", script, str(self.root), str(ROOT / "src"),
                                 str(ROOT / "tests")], capture_output=True, timeout=30)
        self.assertEqual(result.returncode, 9, result.stderr)
        with self.assertRaises(NotFound):
            self.store.get("claim:half")
        self.assertFalse(self.store.problems())
        with self.store.change("after", actor="tester") as change:
            change.save(claim("half"))
        self.assertEqual(self.store.get("claim:half").rev, 1)

    def test_a_look_after_a_writer_was_killed_while_it_saved(self):
        """The half of a change that reached the file has to be undone first, and a look that may not write cannot do that."""
        self.seed()
        before = self.store.last_event()
        self.store.close()
        script = (
            "import os, sqlite3, sys\n"
            "db = sqlite3.connect(sys.argv[1], isolation_level=None)\n"
            "db.execute('PRAGMA cache_size=5')\n"  # So the change reaches the file before it is complete.
            "db.execute('BEGIN IMMEDIATE')\n"
            "db.execute('CREATE TABLE half(x)')\n"
            "db.executemany('INSERT INTO half VALUES(?)', [('a' * 900,)] * 400)\n"
            "os._exit(9)\n")
        path = self.root / "kazproof.sqlite3"
        result = subprocess.run([sys.executable, "-B", "-c", script, str(path)], capture_output=True, timeout=30)
        self.assertEqual(result.returncode, 9, result.stderr)
        journal = path.with_name(path.name + "-journal")
        self.assertTrue(journal.stat().st_size)
        with closing(sqlite3.connect(f"{path.as_uri()}?mode=ro", uri=True)) as raw, self.assertRaises(sqlite3.OperationalError):
            raw.execute("SELECT count(*) FROM event").fetchone()  # The state that this test is about.
        with Store.open(self.root, readonly=True) as store:
            self.assertEqual(store.last_event(), before)
            self.assertFalse(store.problems())
            with self.assertRaises(sqlite3.OperationalError):
                store.db.execute("DELETE FROM lookup")  # It is still a look.
        self.assertFalse(journal.exists())

    def test_simultaneous_writers_are_serialized(self):
        self.seed()
        failures, barrier = [], threading.Barrier(4)

        def write(number):
            try:
                with Store.open(self.root, clock=self.clock, wait=10) as store:
                    barrier.wait()
                    for step in range(5):
                        with store.change("parallel", actor=f"writer-{number}") as change:
                            change.save(claim(f"w{number}-{step}"))
            except Exception as error:  # reported below, a thread cannot fail the test directly
                failures.append(error)
        threads = [threading.Thread(target=write, args=(n,)) for n in range(4)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        self.assertEqual(failures, [])
        self.assertEqual(len(list(self.store.heads("claim"))), 21)
        self.assertFalse(self.store.problems())

    def test_busy_workspace_reports_conflict(self):
        with self.store.change("long", actor="one") as change:
            change.save(claim())
            with Store.open(self.root, wait=0) as other:
                self.assertEqual(list(other.heads("claim")), [], "readers keep the last committed view")
                with self.assertRaisesRegex(Conflict, "another process"):
                    with other.change("second", actor="two"):
                        pass

    def test_read_only_view_cannot_write(self):
        self.seed()
        with Store.open(self.root, readonly=True) as view:
            self.assertEqual(view.get("claim:retention"), claim())
            with self.assertRaisesRegex(InvalidInput, "read-only"):
                with view.change("x", actor="tester"):
                    pass

    def test_derived_tables_rebuild_from_history(self):
        self.seed()
        raw = sqlite3.connect(self.root / "kazproof.sqlite3")
        self.addCleanup(raw.close)
        raw.execute("DELETE FROM head")
        raw.execute("DELETE FROM reference")
        raw.commit()
        self.assertTrue(self.store.problems())
        self.store.rebuild()
        self.assertFalse(self.store.problems())
        self.assertEqual([o.id for o in self.store.referrers("claim:retention")], ["occ:help-en"])


class RunTests(Workspace):
    def test_cursor_resumes_only_the_same_input(self):
        run = self.store.start_run("import", "a" * 64, owner="job-1")
        with self.store.change("import", actor="tester", run=run) as change:
            change.save(claim("one"))
            run.advance(100, {"rows": 100})
        self.assertEqual(self.store.run(run.id).cursor, 100)
        with self.assertRaisesRegex(Conflict, "job-1"):
            self.store.start_run("import", "a" * 64, owner="job-2")
        self.clock.advance(hours=1)
        again = self.store.start_run("import", "a" * 64, owner="job-2")
        self.assertEqual((again.id, again.cursor, again.attempt), (run.id, 100, 2))
        # The first worker lost its lease and must not move the cursor.
        with self.assertRaisesRegex(Conflict, "lease"):
            run.advance(200)
        again.finish("completed", {"rows": 100})
        self.assertEqual(self.store.run(run.id).status, "completed")
        fresh = self.store.start_run("import", "b" * 64, owner="job-3", predecessor=run.id)
        self.assertNotEqual(fresh.id, run.id)
        self.assertEqual(self.store.run(fresh.id).predecessor, run.id)

    def test_cursor_rolls_back_with_its_output(self):
        run = self.store.start_run("import", "a" * 64, owner="job")
        with self.assertRaises(RuntimeError):
            with self.store.change("import", actor="tester", run=run) as change:
                change.save(claim("one"))
                run.advance(10)
                raise RuntimeError("cancelled")
        self.assertEqual(self.store.run(run.id).cursor, 0)
        self.assertEqual(list(self.store.heads("claim")), [])

    def write(self, name: str, operation: str = "other") -> int:
        with self.store.change(operation, actor="tester") as change:
            change.save(claim(name))
        return self.store.last_event()[0]

    def test_what_was_stored_meanwhile_is_told_by_number(self):
        """The clock stands still, so the times say nothing."""
        self.write("before")
        run = self.store.start_run("audit", "a" * 64, owner="job")
        mine = [self.write("one")]
        run.advance(1, {"rows": 1})
        self.assertEqual(self.store.events_of(run.id), mine)  # It is still under way.
        mine.append(self.write("two"))
        run.finish("completed", {"rows": 2})
        after = self.write("after")
        self.assertEqual(self.store.events_of(run.id), mine)
        self.assertEqual(self.store.run(run.id).stats, {"rows": 2})  # The results hold nothing of it.
        empty = self.store.start_run("audit", "b" * 64, owner="job")
        empty.finish("completed")
        self.assertEqual((self.store.events_of(empty.id), self.store.run(empty.id).stats), ([], {}))
        inside = self.store.start_run("import", "c" * 64, owner="job")
        with self.store.change("import", actor="tester") as change:
            change.save(claim("three"))
            inside.finish("completed", {"rows": 3})
        self.write("four")
        self.assertEqual(self.store.events_of(inside.id), [after + 1])
        idle = self.store.start_run("import", "d" * 64, owner="job")
        with self.store.change("import", actor="tester"):
            idle.finish("completed")
        self.write("five")
        self.assertEqual(self.store.events_of(idle.id), [])

    def test_a_change_that_wrote_nothing_reads_no_results_of_other_runs(self):
        """Results of a large check have some megabytes, and there is one more with each check."""
        self.write("before")
        self.store.start_run("audit", "a" * 64, owner="job").finish("completed", {"rows": 1})
        asked = []
        self.store.db.set_trace_callback(asked.append)
        with self.store.change("other", actor="tester"):
            pass
        self.store.db.set_trace_callback(None)
        self.assertTrue(asked)
        self.assertEqual([x for x in asked if re.search(r"\b(FROM|UPDATE) run\b", x)], [])

    def test_a_run_that_was_given_up_or_continued_keeps_its_place(self):
        run = self.store.start_run("audit", "a" * 64, owner="job")
        mine = [self.write("one")]
        run = self.store.start_run("audit", "a" * 64, owner="job")
        mine.append(self.write("two"))
        self.store.start_run("audit", "b" * 64, owner="job")
        self.write("three")
        self.assertEqual((self.store.run(run.id).status, self.store.events_of(run.id)), ("abandoned", mine))

    def test_damaged_results_stop_no_new_run(self):
        run = self.store.start_run("audit", "a" * 64, owner="job")
        self.store.db.execute("UPDATE run SET stats='{' WHERE id=?", (run.id,))
        self.assertNotEqual(self.store.start_run("audit", "b" * 64, owner="job").id, run.id)
        with closing(Store.open(self.root)) as other:  # It has changed nothing yet.
            other.start_run("site", "b" * 64, owner="job").finish("completed")

    def test_an_older_run_is_told_by_time(self):
        """An earlier version kept no number."""
        first = self.write("before")
        self.clock.advance(seconds=5)
        run = self.store.start_run("audit", "a" * 64, owner="job")
        mine = self.write("one")
        run.finish("completed", {"rows": 1})
        self.store.db.execute("UPDATE run SET stats=? WHERE id=?", ('{"rows":1}', run.id))
        self.clock.advance(seconds=5)
        self.write("after")
        self.assertEqual((self.store.events_of(run.id), self.store.run(run.id).stats), ([mine], {"rows": 1}))
        self.assertGreater(mine, first)

    def test_changed_input_abandons_the_interrupted_run(self):
        run = self.store.start_run("import", "a" * 64, owner="job")
        self.clock.advance(hours=1)
        other = self.store.start_run("import", "b" * 64, owner="job", predecessor=run.id)
        self.assertEqual(self.store.run(run.id).status, "abandoned")
        self.assertEqual(self.store.run(other.id).predecessor, run.id)


class RecoveryTests(Workspace):
    def test_backup_and_restore_to_a_new_root(self):
        self.seed()
        digest = self.store.blobs.put(b"manifest")
        with self.store.change("receipt", actor="tester") as change:
            from kazproof.domain.records import Receipt
            change.save(Receipt(id="receipt:x", rev=1, project=PROJECT, name="x", method="m", outcome="passed",
                                performed_at="2027-07-01T00:00:00Z", artifact=digest))
        self.store.blobs.put(b"unreferenced")
        report = backup(self.store, self.base / "copy")
        self.assertEqual(report["blobs"], 1)
        target = self.base / "elsewhere" / "state"
        restored = restore(self.base / "copy", target)
        self.addCleanup(restored.close)
        self.assertEqual(list(restored.events()), list(self.store.events()))
        self.assertEqual(restored.blobs.get(digest), b"manifest")
        self.assertFalse(restored.problems())
        with self.assertRaisesRegex(InvalidInput, "exists"):
            restore(self.base / "copy", target)
        with self.assertRaisesRegex(InvalidInput, "exists"):
            backup(self.store, self.base / "copy")

    def test_incomplete_or_altered_backup_is_refused(self):
        digest = self.store.blobs.put(b"manifest")
        with self.store.change("receipt", actor="tester") as change:
            from kazproof.domain.records import Receipt
            change.save(Receipt(id="receipt:x", rev=1, project=PROJECT, name="x", method="m", outcome="passed",
                                performed_at="2027-07-01T00:00:00Z", artifact=digest))
        good = self.base / "good"
        backup(self.store, good)
        blob = next(p for p in (good / "blobs").rglob("*") if p.is_file())

        def broken(name, act):
            copy = self.base / name
            shutil.copytree(good, copy)
            act(copy)
            target = self.base / (name + "-state")
            with self.subTest(name=name), self.assertRaises(IntegrityError):
                restore(copy, target)
            self.assertFalse(target.exists())
        broken("missing", lambda c: (c / blob.relative_to(good)).unlink())
        broken("changed", lambda c: (os.chmod(c / blob.relative_to(good), 0o600),
                                     (c / blob.relative_to(good)).write_bytes(b"x")))
        broken("database", lambda c: (c / "kazproof.sqlite3").write_bytes(b"not a database"))

        def forget(copy):  # Runs are not a part of the history, so only the digest of the whole file notices this.
            db = sqlite3.connect(copy / "kazproof.sqlite3")
            db.execute("PRAGMA user_version=7")
            db.execute("CREATE TABLE more(a)")
            db.commit()
            db.close()
        broken("table", forget)
        broken("manifest", lambda c: (c / "backup.json").write_text("{}", encoding="utf-8"))
        with self.store.change("dangling", actor="tester") as change:
            self.store.blobs.path(digest).chmod(0o600)
            self.store.blobs.path(digest).unlink()
            change.save(claim())
        with self.assertRaisesRegex(IntegrityError, "missing"):
            backup(self.store, self.base / "partial")
        self.assertFalse((self.base / "partial").exists())


class MigrationTests(Workspace):
    def test_interrupted_migration_keeps_the_previous_version(self):
        self.seed()
        self.store.close()
        current = database.VERSION
        bad = {**database.MIGRATIONS, current + 1: "CREATE TABLE extra(a); INSERT INTO extra VALUES(1); BROKEN;"}
        with patch.object(database, "MIGRATIONS", bad), patch.object(database, "VERSION", current + 1):
            with self.assertRaisesRegex(InvalidInput, "upgrade"):
                Store.open(self.root)
            with self.assertRaises(IntegrityError):
                Store.upgrade(self.root)
        self.store = Store.open(self.root)
        self.assertFalse(self.store.problems())
        self.assertEqual(self.store.get("claim:retention"), claim())

    def test_upgrade_from_every_earlier_format(self):
        """The fixtures are dumps of workspaces that the earlier storage code wrote."""
        self.store.close()
        for number in range(1, database.VERSION):
            with self.subTest(format=number):
                old = self.base / f"format-{number}"
                (old / "blobs").mkdir(parents=True)
                with closing(sqlite3.connect(old / database.FILE)) as db:
                    db.executescript((ROOT / "tests/fixtures" / f"format-{number}.sql").read_text(encoding="utf-8"))
                    expected = db.execute("SELECT * FROM event ORDER BY seq").fetchall()
                with self.assertRaisesRegex(InvalidInput, "needs kazproof workspace upgrade"):
                    Store.open(old)
                report = Store.upgrade(old)
                self.assertEqual((report["from"], report["to"]), (number, database.VERSION))
                with Store.open(old, clock=self.clock) as store:
                    self.assertEqual(store.db.execute("SELECT * FROM event ORDER BY seq").fetchall(), expected)
                    self.assertFalse(store.problems())
                    self.assertEqual(store.get("claim:retention"), claim())
                    self.assertEqual(store.lookup("path", "source:help guide.md"), ["occ:help-en"])
                    self.assertEqual([x.id for x in store.runs()], ["run:old"])
                    later = store.start_run("import", "b" * 64, owner="job")
                    self.assertEqual([x.id for x in store.runs()], ["run:old", later.id])
        self.store = Store.open(self.root)

    def test_successful_migration_keeps_history_and_a_backup(self):
        self.seed()
        self.store.close()
        current = database.VERSION
        good = {**database.MIGRATIONS, current + 1: "CREATE TABLE extra(a); INSERT INTO extra VALUES('a;b');"}
        with patch.object(database, "MIGRATIONS", good), patch.object(database, "VERSION", current + 1):
            report = Store.upgrade(self.root)
            self.assertEqual((report["from"], report["to"]), (current, current + 1))
            self.assertTrue((self.root / report["backup"]).is_file())
            with Store.open(self.root) as store:
                self.assertEqual(store.get("claim:retention"), claim())
                self.assertFalse(store.problems())
        # The newer format is refused by the older release and the backup still opens there.
        with self.assertRaisesRegex(InvalidInput, "newer"):
            Store.open(self.root)
        shutil.copyfile(self.root / report["backup"], self.root / "kazproof.sqlite3")
        self.store = Store.open(self.root)
        self.assertEqual(self.store.get("claim:retention"), claim())

    def test_storing_again_repairs_damage_of_the_same_size(self):
        digest = self.store.blobs.put(b"thirty")
        self.store.blobs.path(digest).write_bytes(b"ninety")
        self.assertEqual(self.store.blobs.put(b"thirty"), digest)
        self.assertEqual(self.store.blobs.get(digest), b"thirty")

    def test_foreign_or_damaged_state_is_never_adopted(self):
        other = self.base / "other"
        other.mkdir()
        (other / "notes.txt").write_text("mine", encoding="utf-8")
        with self.assertRaisesRegex(InvalidInput, "not empty"):
            Store.create(other, PROJECT, actor="tester")
        self.assertEqual([p.name for p in other.iterdir()], ["notes.txt"])
        with self.assertRaisesRegex(InvalidInput, "init"):
            Store.open(other)
        sqlite3.connect(other / "kazproof.sqlite3").execute("CREATE TABLE a(b)").connection.close()
        with self.assertRaises(InvalidInput):
            Store.open(other)

    def test_a_database_that_would_do_more_than_it_is_told(self):
        """The rules and the views in a database act inside of this program. It accepts only its own."""
        self.seed()
        good = self.base / "good"
        backup(self.store, good)
        for name, script in {
            "trigger": "CREATE TRIGGER quiet AFTER INSERT ON run BEGIN DELETE FROM head; END",
            "own name": "DROP TRIGGER event_update; CREATE TRIGGER event_update AFTER INSERT ON run BEGIN DELETE FROM head; END",
            "view": "ALTER TABLE run RENAME TO other; CREATE VIEW run AS SELECT * FROM other",
            "column": "ALTER TABLE head ADD COLUMN more TEXT",
            "missing": "DROP TABLE lookup",
        }.items():
            with self.subTest(name=name):
                copy = self.base / name
                shutil.copytree(good, copy)
                with closing(sqlite3.connect(copy / database.FILE)) as db:
                    db.executescript(script)
                meta = json.loads((copy / "backup.json").read_text(encoding="utf-8"))  # Whoever changes a copy can also write its digest.
                meta["database"] = digest_bytes((copy / database.FILE).read_bytes())
                (copy / "backup.json").write_text(json.dumps(meta), encoding="utf-8")
                for readonly in (True, False):
                    with self.assertRaisesRegex(IntegrityError, "not by this program"):
                        Store.open(copy, readonly=readonly).close()
                self.assertEqual(looked_at(copy)["problems"], ["backup database is damaged"])
                with self.assertRaisesRegex(IntegrityError, "damaged"):
                    restore(copy, self.base / f"{name}-state")
                self.assertFalse((self.base / f"{name}-state").exists())


class InitTests(unittest.TestCase):
    def test_init_is_repeatable_and_touches_only_state(self):
        with tempfile.TemporaryDirectory() as folder:
            base = Path(folder).resolve()
            shutil.copyfile(ROOT / "examples/project.toml", base / "project.toml")
            env = dict(os.environ, PYTHONPATH=str(ROOT / "src"), PYTHONUTF8="1")

            def run(*args, code=0):
                result = subprocess.run([sys.executable, "-B", "-m", "kazproof", *map(str, args)], cwd=base, env=env,
                                        capture_output=True, text=True, encoding="utf-8", timeout=30)
                self.assertEqual(result.returncode, code, result.stderr)
                self.assertNotIn("Traceback", result.stderr)
                return result
            first = json.loads(run("init", "project.toml", "--json").stdout)
            self.assertTrue(first["result"]["created"])
            again = json.loads(run("init", "project.toml", "--json").stdout)
            self.assertFalse(again["result"]["created"])
            self.assertEqual(sorted(p.name for p in base.iterdir()), [".kazproof", "project.toml"])
            check = json.loads(run("workspace", "check", "project.toml", "--json").stdout)
            self.assertEqual(check["result"]["problems"], [])
            text = (base / "project.toml").read_text("utf8").replace('project = "sample-help"', 'project = "another"')
            (base / "project.toml").write_text(text, encoding="utf8")
            self.assertIn("sample-help", run("init", "project.toml", code=2).stderr)


if __name__ == "__main__":
    unittest.main()
