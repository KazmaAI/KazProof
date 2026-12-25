"""A source can lie anywhere on the computer, and only the operator says where."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import os
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests")]

from kazproof.app.capture import snapshot
from kazproof.app.workspace import outside
from kazproof.domain.errors import InvalidInput
from kazproof.project import load_project
from support.project import GIT, ProjectCase

SOURCE = """
[[sources]]
id = "docs"
kind = "files"
elsewhere = true
role = "publication"

[[sources]]
id = "product"
kind = "files"
root = "product"
role = "behavior"
"""
CLAIMS = """schema = 1
[[selectors]]
id = "keep"
source = "product"
path = "settings.toml"
key = "keep_days"
[[claims]]
id = "retention"
text = "Records are kept for 30 days."
subject = "retention"
operator = "eq"
value = 30
unit = "day"
evidence = ["keep"]
[[claims.occurrences]]
source = "docs"
path = "keep.md"
"""


class ElsewhereTests(ProjectCase):
    def setUp(self):
        super().setUp()
        self.home = self.base / "check"
        self.docs = self.base / "company" / "help"
        self.docs.mkdir(parents=True)
        (self.docs / "keep.md").write_text("# Keep\n\nRecords are kept for 30 days.\n", encoding="utf-8")
        self.project()
        self.allowed = self.base / "allowed.toml"
        self.allow(self.docs)

    def project(self, sources: str = SOURCE) -> None:
        self.write("check/project.toml", 'schema = 1\nproject = "sample"\nas_of = "2027-07-01T00:00:00Z"\nlanguages = ["en"]\n' + sources + '\n[[rules]]\nid = "limits"\nquestion = "behavior"\nwithin = "help"\nauthority = ["product"]\ntargets = ["docs"]\nrequire_approval = false\n')
        self.write("check/product/settings.toml", "keep_days = 30\n")
        self.write("check/claims.toml", CLAIMS)
        self.config = self.home / "project.toml"

    def allow(self, folder: Path | str, more: str = "", source: str = "docs") -> None:
        path = folder.as_posix() if isinstance(folder, Path) else folder
        self.allowed.write_text(f'schema = 1\nproject = "sample"\n[[folder]]\nsource = "{source}"\npath = "{path}"\n{more}', encoding="utf-8")

    def snapshot(self, *args: object, code: int = 0) -> dict:
        return self.result("snapshot", self.config, "--permissions", self.allowed, *args, code=code)["sources"][0]

    def test_a_folder_elsewhere_is_checked_like_any_other(self):
        self.cli("init", self.config)
        first = self.snapshot()
        self.assertEqual((first["source"], first["artifacts"], first["completeness"]), ("docs", 1, "complete"))
        self.cli("claims", self.config, self.home / "claims.toml")
        self.cli("audit", self.config, "--permissions", self.allowed)
        self.write("check/product/settings.toml", "keep_days = 14\n")
        self.assertIn("docs/keep.md:3", self.cli("watch", self.config, "--permissions", self.allowed, code=1))
        (self.docs / "keep.md").write_text("# Keep\n\nRecords are kept for 14 days.\n", encoding="utf-8")
        self.assertTrue(self.snapshot()["changed"])
        self.assertEqual([p.name for p in self.docs.iterdir()], ["keep.md"])  # Nothing was written there.

    def test_nothing_that_is_stored_or_reported_names_the_folder(self):
        self.cli("init", self.config)
        self.snapshot()
        self.cli("claims", self.config, self.home / "claims.toml")
        self.cli("audit", self.config, "--permissions", self.allowed)
        self.cli("report", self.config, "--output", self.base / "out", "--format", "html", "--format", "json", "--format", "markdown")
        names = {self.base.name.encode(), b"company"}
        for path in [*(self.home / ".kazproof").rglob("*"), *(self.base / "out").rglob("*")]:
            if path.is_file():
                data = path.read_bytes()
                self.assertFalse([n for n in names if n in data], path.name)

    def test_every_command_of_a_project_takes_the_same_options(self):
        """A person or an agent gives each command the permission file. One that needs nothing from it only looks whether it belongs to the project."""
        given = ("--permissions", self.allowed)
        self.cli("init", self.config, *given)
        for words in (("snapshot",), ("extract",), ("audit",), ("status",), ("next",), ("inbox",), ("review", "list"), ("review", "search"), ("review", "earlier"), ("statements",), ("sources",), ("documents",)):
            if words != ("extract",):
                self.cli(*words, self.config, *given, code=None)
            else:
                self.cli(*words, self.config, code=None)
        self.allowed.write_text(self.allowed.read_text(encoding="utf-8").replace("schema = 1", "schema = 7"), encoding="utf-8")
        for words in (("next",), ("review", "search")):
            self.cli(*words, self.config, *given, code=2)
            self.cli(*words, self.config, code=None)

    def test_without_the_permission_nothing_is_read(self):
        self.cli("init", self.config)
        out = self.cli("snapshot", self.config, code=3)
        self.assertIn("reading a folder outside of the project needs a permission file, name it with --permissions", out)
        self.allow(self.docs, source="other")
        self.assertIn("names no folder for docs", self.snapshot(code=3)["gaps"][0]["detail"])
        self.allow(self.docs, 'until = "2020-01-01"\n')
        self.assertIn("ended on 2020-01-01", self.snapshot(code=3)["gaps"][0]["detail"])
        self.assertEqual(self.snapshot(code=3)["snapshot"], None)
        self.allow(self.docs, 'until = "2999-01-01"\n')
        self.snapshot()

    def test_the_last_capture_counts_for_some_days(self):
        self.cli("init", self.config)
        self.snapshot()
        self.cli("claims", self.config, self.home / "claims.toml")
        self.assertIn("docs was not read now, this is the capture of ", self.cli("audit", self.config))
        now = datetime.now(timezone.utc).replace(microsecond=0)
        late = snapshot(self.config, clock=lambda: now + timedelta(days=8))
        self.assertIn("max_age_days is 7", str(late.result))
        self.assertEqual(late.completeness, "partial")

    def test_a_folder_that_is_gone_stays_a_gap_until_it_is_read_again(self):
        self.cli("init", self.config)
        self.snapshot()
        self.cli("claims", self.config, self.home / "claims.toml")
        self.docs.rename(self.docs.parent / "moved")
        self.assertEqual(self.snapshot(code=3)["gaps"][0]["reason"], "source_unavailable")
        self.assertIn("could not be read when it was last asked for", str(self.result("audit", self.config, code=3)))
        (self.docs.parent / "moved").rename(self.docs)
        self.snapshot()
        self.cli("audit", self.config, "--permissions", self.allowed)

    def test_the_project_file_cannot_name_the_folder(self):
        for given, said in ((f'root = "{self.docs.as_posix()}"', "elsewhere = true instead"), ('root = "../company/help"', "elsewhere = true instead"), ("elsewhere = false", "expected true, or root instead"), ('elsewhere = true\nroot = "docs"', "unknown key sources[0].root"),
                            ('elsewhere = "C:/docs"', "expected true"), ("elsewhere = true\nmax_age_days = 0", "from 1 to 3650"), ("elsewhere = true\nstart = [\"a\"]", "unknown key")):
            with self.subTest(given):
                self.project(SOURCE.replace("elsewhere = true", given))
                self.cli("doctor", self.config, code=2)
                self.assertIn(said, self.stderr)
        for kind in ("live", "feed"):
            self.project(SOURCE.replace('kind = "files"\nelsewhere', f'kind = "{kind}"\nelsewhere'))
            self.cli("doctor", self.config, code=2)

    def test_folders_that_would_read_the_state_or_another_source_are_refused(self):
        self.cli("init", self.config)
        for folder, said in ((self.base, "overlaps with the state"), (self.home, "overlaps with the state"), (self.home / "product", "overlaps with the source product"), (self.home / "reports", "overlaps with the reports")):
            with self.subTest(folder.name):
                self.allow(folder)
                self.cli("snapshot", self.config, "--permissions", self.allowed, code=2)
                self.assertIn(said, self.stderr)
        self.project(SOURCE.replace('root = "product"', "elsewhere = true"))
        self.allow(self.docs, f'[[folder]]\nsource = "product"\npath = "{self.docs.parent.as_posix()}"\n')
        self.cli("snapshot", self.config, "--permissions", self.allowed, code=2)
        self.assertIn("overlaps with the source", self.stderr)

    def test_paths_that_name_no_folder_of_this_computer(self):
        self.cli("init", self.config)
        for given in ("company/help", "../company/help", (self.docs / ".." / "help").as_posix(), *(["C:docs", "//?/C:/docs", "//server/share"] if os.name == "nt" else [])):
            with self.subTest(given):
                self.allow(given)
                self.cli("snapshot", self.config, "--permissions", self.allowed, code=2)
                self.assertIn("expected the whole path of a folder", self.stderr)
        self.allow("C:\\work\\docs")
        self.cli("snapshot", self.config, "--permissions", self.allowed, code=2)
        self.assertIn("Write / instead of \\ in paths", self.stderr)
        self.allow(self.docs, f'[[folder]]\nsource = "docs"\npath = "{self.docs.as_posix()}"\n')
        self.cli("snapshot", self.config, "--permissions", self.allowed, code=2)
        self.assertIn("repeats docs", self.stderr)

    def test_nothing_is_written_into_the_folder(self):
        self.cli("init", self.config)
        self.snapshot()
        project = load_project(self.config, permissions=self.allowed)
        for place in (self.docs, self.docs / "reports", self.base):
            with self.assertRaises(InvalidInput):
                outside(project, place)
        outside(project, self.base / "out")

    @unittest.skipUnless(GIT, "needs git")
    def test_a_repository_elsewhere(self):
        """Only committed content counts, and the repository may even hold the project."""
        repository = self.base / "company"
        self.git(repository, "init", "-q")
        self.commit(repository, "First")
        (self.docs / "keep.md").write_text("not committed", encoding="utf-8")
        self.project(SOURCE.replace('kind = "files"\nelsewhere', 'kind = "git"\nelsewhere'))
        self.cli("init", self.config)
        for folder in (self.docs, repository):
            self.allow(folder)
            self.assertEqual(self.snapshot()["artifacts"], 1)
        self.assertIn("Records are kept for 30 days.", self.cli("read", self.config, "docs", "help/keep.md"))
        self.allow(self.home)
        self.assertEqual(self.snapshot(code=3)["gaps"][0]["reason"], "source_unavailable")


if __name__ == "__main__":
    unittest.main()
