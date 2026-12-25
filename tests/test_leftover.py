"""What a program that was killed leaves behind goes with the next start, and nothing else does."""
from __future__ import annotations

import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests")]

from kazproof.interfaces.window.home import Home
from kazproof.storage import leftover, recovery
from kazproof.storage.blobs import BlobStore, write_atomic
from kazproof.storage.store import Store
from support.away import links
from support.project import ProjectCase, source_toml

# Every one of these stops in the middle, with a file or folder that is half finished. A line on the output says so.
HALF = {
    "a folder of the window": "from kazproof.interfaces.window.actions.reports import SHELF; (SHELF.folder() / 'report.html').write_text('half'); wait()",
    "a check of a change": "import tempfile; from kazproof.storage import leftover; kept = tempfile.TemporaryDirectory(prefix=leftover.begins('change')); wait()",
    "a file": "from kazproof.storage import blobs; blobs.os.replace = wait; blobs.write_atomic(place / 'notes.txt', b'half')",
    "content of a state": "from kazproof.storage import blobs; blobs.os.replace = wait; blobs.BlobStore(place / '.kazproof/blobs').put(b'half')",
    "a backup": "from kazproof.storage import recovery, store; recovery.write_atomic = wait; recovery.backup(store.Store.open(place / '.kazproof', readonly=True), place / 'saves/copy')",
    "a new state": "from kazproof.storage import store; store.write_atomic = wait; store.Store.create(place / 'other/.kazproof', 'p', actor='a')",
}
BEGIN = "import sys, time\nfrom pathlib import Path\nplace = Path(sys.argv[1])\ndef wait(*_):\n    print('there', flush=True)\n    time.sleep(120)\n"


def content(place: Path) -> set[str]:
    return {p.relative_to(place).as_posix() for p in place.rglob("*")}


class LeftoverTests(ProjectCase):
    def setUp(self):
        super().setUp()
        self.temporary = self.base / "temporary"
        self.temporary.mkdir()
        for target in (patch.object(tempfile, "tempdir", str(self.temporary)), patch.object(leftover, "_mine", None), patch.object(leftover, "_looked", set())):
            target.start()
            self.addCleanup(target.stop)
        self.addCleanup(lambda: leftover._mine and leftover._mine[2] >= 0 and leftover._end(leftover._mine[2], leftover._held(leftover._mine[1]), os.getpid()))
        self.place = self.base / "work"
        for name in ("work", "work/saves", "work/other", "work/help", "home"):
            (self.base / name).mkdir()
        self.write("work/project.toml", 'schema = 1\nproject = "sample-help"\nlanguages = ["en"]\nas_of = "2027-07-02T00:00:00Z"\n' + source_toml("help"))
        self.cli("init", self.place / "project.toml")
        self.home = Home(self.base / "home")
        self.home.remember(self.place / "project.toml")
        (self.place / "saves/first").mkdir()
        self.home.save("one", {"folder": str(self.place / "saves/first"), "at": "2027-01-01T00:00:00Z", "events": 1})
        self.home.save("two", {"folder": str(self.place / "other/first"), "at": "2027-01-01T00:00:00Z", "events": 1})

    def half(self, code: str) -> subprocess.Popen:
        env = {**os.environ, "PYTHONPATH": str(ROOT / "src"), "TEMP": str(self.temporary), "TMP": str(self.temporary), "TMPDIR": str(self.temporary)}
        program = subprocess.Popen([sys.executable, "-B", "-c", BEGIN + code, str(self.place)], env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE)

        def end():
            program.kill()
            program.communicate()
        self.addCleanup(end)
        if program.stdout.readline().strip() != b"there":
            self.fail(program.communicate()[1].decode())
        return program

    def everything(self) -> set[str]:
        return {x for x in content(self.base) if leftover.ALIVE not in x}

    def test_the_next_start_removes_what_a_killed_program_left(self):
        for name, code in HALF.items():
            with self.subTest(name):
                self.home.clear_up()
                before = self.everything()
                program = self.half(code)
                during = self.everything()
                self.assertGreater(len(during - before), 0, "a control: something is half finished")
                self.home.clear_up()
                self.assertEqual(self.everything(), during, "it is still at work")
                program.kill()
                program.wait()
                self.assertGreater(self.home.clear_up(), 0)
                self.assertEqual({x for x in self.everything() if not x.endswith("blobs/" + x[-2:])}, {x for x in before if not x.endswith("blobs/" + x[-2:])})

    def test_a_place_that_nobody_noted_before(self):
        """The first backup into a folder can be the one that is killed. A copy of the documents would lie there for ever."""
        (self.place / "elsewhere").mkdir()
        mine = self.write("work/elsewhere/.kazproof-backup-of-anna/letter.txt", "mine")
        for clean in (self.home.clear_up, leftover.clear_temporary):
            program = self.half(HALF["a backup"].replace("saves/copy", "elsewhere/قرص copy"))
            half = [x for x in self.everything() if x.startswith("work/elsewhere/.kazproof-backup-") and "anna" not in x]
            self.assertTrue(half)
            clean()
            self.assertTrue(all((self.base / x).exists() for x in half), "it is still at work")
            program.kill()
            program.wait()
            clean()
            self.assertEqual([x for x in half if (self.base / x).exists()], [])
        self.assertTrue(mine.is_file())

    def test_the_console_cleans_as_well(self):
        """Whoever makes a backup in a place, writes there, or begins to work with a state cleans up after somebody who could not."""
        for name, act in (("a backup", lambda: recovery.backup(store, self.place / "saves/second")), ("a file", lambda: write_atomic(self.place / "other.txt", b"whole")), ("a folder of the window", lambda: leftover.begins("change")),
                          ("content of a state", lambda: store.start_run("snapshot", "0" * 64, owner="a"))):
            with self.subTest(name), Store.open(self.place / ".kazproof") as store:
                program = self.half(HALF[name])
                half = [x for x in self.everything() if Path(x).name.removeprefix(".").startswith("kazproof-") and Path(x).parent.name != "work" or Path(x).name.startswith(".kazproof-tmp-")]
                self.assertTrue(half)
                program.kill()
                program.wait()
                with patch.object(leftover, "_looked", set()):
                    act()
                self.assertEqual([x for x in half if (self.base / x).exists()], [])

    def test_what_kazproof_did_not_make_stays(self):
        old = {
            "work/.tmp-abcd1234": "f", "work/.kazproof-tmp-mine": "f", "work/.kazproof-tmp-ABCD1234": "f", "work/.kazproof-backup-of-anna/letter.txt": "f", "work/.kazproof-backup-abcd1234/letter.txt": "f",
            "work/saves/.kazproof-restore-abcd12345/blobs/x": "f", "temporary/kazproof-window-notes/a.txt": "f", "temporary/kazproof-tests-abcd1234/a.txt": "f", "temporary/.tmp-abcd1234": "f", "work/kazproof-window-abcd1234/a.txt": "f",
            "work/.kazproof/blobs/ab/.tmp-mine": "f", "work/.kazproof/blobs/ab/notes.txt": "f", "work/help/.kazproof-tmp-abcd1234": "f", "work/.kazproof-tmp-abcd1235/a.txt": "f", "work/.kazproof-init-abcd1234": "f",
        }
        for name in old:
            os.utime(self.write(name, "mine"), (1, 1))
        for name in {str(Path(x).parent) for x in old}:
            if "abcd" in name:
                os.utime(self.base / name, (1, 1))
        before = self.everything()
        self.assertEqual(self.home.clear_up(), 0)
        self.assertEqual(self.everything(), before)

    def test_without_the_file_of_its_maker_only_time_tells(self):
        """Work of an earlier release, or of another computer on the same drive."""
        for name in ("home/.tmp-abcd1234", "work/.kazproof/blobs/ab/.tmp-abcd1234", "work/.kazproof/.tmp-abcd1234", "work/.kazproof-tmp-0123abcd-abcd1234", "work/.kazproof-backup-abcd1234/blobs/x", "work/.kazproof-init-0123abcd-abcd1234/blobs/x", "temporary/kazproof-change-abcd1234/x",
                     "temporary/kazproof-window-abcd1234/x", "temporary/kazproof-setup-abcd1234/x"):
            path = self.write(name, "half")
            top = path if "tmp-" in name else next(p for p in path.parents if "abcd1234" in p.name)
            with self.subTest(name):
                self.assertEqual((self.home.clear_up(), top.exists()), (0, True))
                for x in (path, *top.glob("*"), top):
                    os.utime(x, (time.time() - leftover.OLD - 60,) * 2)
                if "window" in name:  # A window stays open for days.
                    self.assertEqual((self.home.clear_up(), top.exists()), (0, True))
                    for x in (path, *top.glob("*"), top):
                        os.utime(x, (time.time() - leftover.LONG - 60,) * 2)
                self.assertEqual((self.home.clear_up(), top.exists()), (1, False))

    def test_a_program_that_was_started_can_outlive_its_starter(self):
        program = self.half("from kazproof.storage import leftover; kept = leftover.folder('ask'); wait()")
        program.kill()
        program.wait()
        self.assertEqual(self.home.clear_up(), 0)
        made, = self.temporary.glob("kazproof-ask-*")
        os.utime(made, (1, 1))
        self.assertEqual((self.home.clear_up(), made.exists()), (1, False))

    def test_links_are_not_followed(self):
        target = self.write("elsewhere/a.txt", "mine").parent
        link = self.place / ".kazproof-backup-abcd1234"
        if os.name == "nt":
            subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(target)], check=True, capture_output=True)
        else:
            link.symlink_to(target, target_is_directory=True)
        os.utime(target, (1, 1))
        if named := links():
            os.symlink(target / "a.txt", self.place / ".kazproof-tmp-abcd1234")
        with patch.object(leftover, "left", lambda path: True):  # However old it is.
            self.assertEqual(self.home.clear_up(), 0)
        self.assertEqual(os.path.lexists(self.place / ".kazproof-tmp-abcd1234"), named)
        self.assertTrue((target / "a.txt").is_file())
        self.assertTrue(os.path.lexists(link))
        (link.unlink if link.is_symlink() else link.rmdir)()

    def test_a_program_that_ends_leaves_nothing(self):
        env = {**os.environ, "PYTHONPATH": str(ROOT / "src"), "TEMP": str(self.temporary), "TMP": str(self.temporary), "TMPDIR": str(self.temporary)}
        before = content(self.temporary)
        subprocess.run([sys.executable, "-B", "-c", "import sys; from pathlib import Path; from kazproof.storage.blobs import write_atomic; write_atomic(Path(sys.argv[1]), b'whole')", str(self.place / "x")], env=env, check=True)
        self.assertEqual(content(self.temporary), before)
        self.assertEqual((self.place / "x").read_bytes(), b"whole")

    def test_a_file_of_a_program_that_is_gone_stays_for_a_day(self):
        gone = self.write(f"temporary/{leftover.ALIVE}0123abcd", b"\0")
        leftover.clear_temporary()
        self.assertTrue(gone.exists())
        os.utime(gone, (1, 1))
        leftover.clear_temporary()
        self.assertFalse(gone.exists())
        mine = leftover._held(leftover._maker())
        os.utime(mine, (1, 1))
        leftover.clear_temporary()
        self.assertTrue(mine.exists())

    def test_without_temporary_files_work_goes_on(self):
        with patch.object(tempfile, "tempdir", str(self.base / "missing")):
            write_atomic(self.place / "x", b"whole")
        self.assertEqual((self.place / "x").read_bytes(), b"whole")
        self.assertEqual(BlobStore(self.place / "b").put(b"x"), BlobStore(self.place / "c").put(b"x"))

    def test_the_page_offers_what_nobody_is_at_work_on(self):
        program = self.half(HALF["a backup"].replace("saves/copy", "copy"))
        listed = lambda: [x["kind"] for x in self.result("workspace", "status", self.place / "project.toml")["needless"]]
        self.assertEqual(listed(), [])
        program.kill()
        program.wait()
        self.assertEqual(listed(), ["unfinished"])


if __name__ == "__main__":
    unittest.main()
