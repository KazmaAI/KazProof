"""The first minutes: a folder is made, documents are copied into it, and a result appears."""
from __future__ import annotations

from datetime import datetime, timezone
import os
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests")]

from kazproof.project import load_project
from support.project import ProjectCase, source_toml

TWO = "# Returns\n\nCustomers can return a parcel within 14 days.\n"


class NothingTests(ProjectCase):
    """An audit that looked at nothing must not seem to have found nothing."""

    def setUp(self):
        super().setUp()
        self.cli("new", self.base / "check")
        self.config = self.base / "check" / "project.toml"

    def test_pages_that_nobody_read(self):
        (self.base / "check/documents/a.md").write_text("Records are kept for 30 days.\n", encoding="utf-8")
        for command in ("audit", "watch", "watch"):
            told = self.cli(command, self.config, code=3)
            self.assertIn("Never read: documents. Use kazproof extract", told)
        self.assertEqual(self.run_json("audit", self.config, code=3)["result"]["never_read"], ["documents"])
        self.cli("extract", self.config)
        found = self.run_json("audit", self.config, code=3)["result"]
        self.assertEqual((found["never_read"], found["state"]["unlinked"]), ([], 1))
        self.assertNotIn("Never read", self.cli("audit", self.config, code=3))

    def test_a_folder_without_documents(self):
        for command in ("compare", "audit", "watch"):
            told = self.cli(command, self.config, code=None if command == "compare" else 3)
        self.assertIn("Nothing was examined, because no source holds a statement", told)

    def test_one_source_of_two(self):
        """Whoever names statements of one source is not told every day that the other one was not read."""
        self.cli("new", self.base / "two", "--governing")
        config = self.base / "two" / "project.toml"
        for name in ("documents", "governing"):
            (self.base / "two" / name / "a.md").write_text("Records are kept for 30 days.\n", encoding="utf-8")
        self.cli("snapshot", config)
        self.cli("extract", config, "--source", "documents")
        self.assertIn("Never read: governing.", self.cli("watch", config, code=None))
        self.assertNotIn("Never read", self.cli("watch", config, code=None))
        self.assertEqual(self.run_json("watch", config, code=None)["result"]["never_read"], ["governing"])

    def test_a_program_states_nothing_on_a_page(self):
        """Its files are evidence. Nobody can read statements from them, so nobody is told to."""
        (self.base / "check/documents/a.md").write_text("Records are kept for 30 days.\n", encoding="utf-8")
        self.write("check/product/settings.toml", "days = 30\n")
        text = self.config.read_text(encoding="utf-8")
        self.config.write_text(text + "\n" + source_toml("product", "files", "product", "behavior", "include = [\"**/*.toml\"]"), encoding="utf-8")
        self.assertEqual(self.run_json("audit", self.config, code=3)["result"]["never_read"], ["documents"])


class StartingTests(ProjectCase):
    def setUp(self):
        super().setUp()
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(self.base)

    def test_four_steps_to_a_first_result(self):
        said = self.cli("new", "my-check", "--governing")
        for part in ("Made my-check", str(Path("my-check/documents")), str(Path("my-check/governing")), f"kazproof compare {Path('my-check/project.toml')}", "--open"):
            self.assertIn(part, said)
        self.write("my-check/documents/returns.md", TWO)
        self.write("my-check/governing/terms.md", TWO.replace("14", "30"))
        self.assertIn("governing: at most 30 days", self.cli("compare", "my-check/project.toml", code=1))
        self.cli("audit", "my-check/project.toml", code=3)
        self.cli("dashboard", "my-check/project.toml")
        self.assertTrue((self.base / "my-check/reports/dashboard/dashboard.en.html").is_file())

    def test_documents_alone_are_compared_with_each_other(self):
        self.assertNotIn("governing", self.cli("new", "my-check"))
        self.write("my-check/documents/a.md", TWO)
        self.write("my-check/documents/b.md", TWO.replace("14", "30"))
        self.assertIn("disagreement", self.cli("compare", "my-check/project.toml", code=1))

    def test_what_is_written(self):
        self.cli("new", "Prüfung 2027!", "--language", "ar", "--language", "en")
        project = load_project(self.base / "Prüfung 2027!" / "project.toml")
        self.assertLess(abs((datetime.now(timezone.utc) - project.as_of).total_seconds()), 600)
        self.assertEqual((project.project, project.languages, [s.id for s in project.sources], project.rules), ("pr-fung-2027", ("ar", "en"), ["documents"], ()))
        self.cli("new", "تدقيق", "--name", "Audit")
        self.cli("new", "مراجعة")
        self.assertEqual([load_project(self.base / x / "project.toml").project for x in ("تدقيق", "مراجعة")], ["Audit", "check"])
        self.assertIn('compare "', self.cli("new", "with blanks"))

    def test_nothing_is_made_after_a_refusal(self):
        for more, said in ((("--name", "two words"), "identifier"), (("--language", "englisch!"), "languages expected")):
            with self.subTest(more):
                self.cli("new", "my-check", *more, code=2)
                self.assertIn(said, self.stderr)
                self.assertFalse((self.base / "my-check").exists())

    def test_a_folder_that_holds_something_is_left_alone(self):
        self.write("mine/notes.md", TWO)
        self.write("file", "x")
        for name in ("mine", "file"):
            self.cli("new", name, code=2)
            self.assertIn("already holds something", self.stderr)
        self.assertEqual([p.name for p in (self.base / "mine").iterdir()], ["notes.md"])
        (self.base / "empty").mkdir()
        self.cli("new", "empty")

    def test_a_missing_project_file_says_what_to_do(self):
        self.cli("init", "project.toml", code=2)
        self.assertIn("there is no project file project.toml here. kazproof new FOLDER makes one", self.stderr)
        self.cli("init", ".", code=2)
        self.assertIn("is a folder, name the project file in it", self.stderr)


if __name__ == "__main__":
    unittest.main()
