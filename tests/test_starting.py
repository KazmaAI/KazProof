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


class UnknownFormatTests(ProjectCase):
    """A document that nobody can read must not seem to be a document in which nothing is wrong."""

    FORMATS = {"a.odt": "OpenDocument", "a.ods": "OpenDocument", "a.odp": "OpenDocument", "a.rtf": "RTF", "a.epub": "EPUB", "a.adoc": "AsciiDoc", "a.asciidoc": "AsciiDoc", "a.tex": "LaTeX",
               "a.org": "Org", "a.textile": "Textile", "a.wiki": "wiki text", "a.mediawiki": "wiki text", "a.ipynb": "notebooks", "a.eml": "mail", "a.msg": "mail", "a.pages": "Pages", "a.numbers": "Numbers"}

    def setUp(self):
        super().setUp()
        self.cli("new", self.base / "check")
        self.config = self.base / "check" / "project.toml"

    def put(self, name: str, text: str = "Records are kept for 30 days.\n") -> None:
        self.write(f"check/documents/{name}", text)

    def test_every_format_is_named_each_time(self):
        self.put("page.md")
        for name in self.FORMATS:
            self.put(name)
        self.write("check/product/tool.py", "import argparse\nargparse.ArgumentParser(prog='tool').add_argument('--days')\n")
        text = self.config.read_text(encoding="utf-8")
        self.config.write_text(text + "\n" + source_toml("product", "files", "product", "behavior"), encoding="utf-8")
        self.cli("snapshot", self.config)
        for command in ("extract", "extract", "compare", "compare", "audit", "audit", "inventory"):
            found = self.run_json(command, self.config, code=3)
            told = {g["subject"].partition(" ")[0]: g["detail"] for g in found["diagnostics"] if g["reason"] == "unreadable"}
            self.assertEqual(list(told), sorted(told), command)
            self.assertEqual({name: detail.partition("no reader for ")[2].partition(",")[0] for name, detail in told.items()}, self.FORMATS, command)
        self.assertIn("a.adoc page (unreadable) there is no reader for AsciiDoc, save the file in another format or leave it out with exclude", self.cli("extract", self.config, code=3))
        self.assertEqual([s["path"] for s in self.run_json("statements", self.config)["result"]["statements"]], ["page.md"])

    def test_nothing_else_is_there(self):
        self.put("only.adoc")
        self.cli("snapshot", self.config)
        self.cli("extract", self.config, code=3)
        found = self.run_json("audit", self.config, code=3)["result"]
        self.assertEqual((found["never_read"], found["state"]["unread_pages"]), ([], 1))

    def test_everything_else_is_right(self):
        """One page is supported. The other one is damaged, so nobody knows whether it is right, on no day."""
        self.put("page.md")
        self.put("damaged.docx")
        self.write("check/product/settings.toml", "days = 30\n")
        text = self.config.read_text(encoding="utf-8")
        self.config.write_text(text + "\n" + source_toml("product", "files", "product", "behavior"), encoding="utf-8")
        claims = self.write("check/claims.toml", """schema = 1
[[selectors]]
id = "days"
source = "product"
path = "settings.toml"
key = "days"
[[claims]]
id = "records"
text = "Records are kept for 30 days."
subject = "records.days"
operator = "eq"
value = 30
question = "behavior"
evidence = ["days"]
[[claims.occurrences]]
source = "documents"
path = "page.md"
""")
        self.cli("snapshot", self.config)
        self.cli("claims", self.config, claims)
        self.cli("extract", self.config, code=3)
        for command, line in (("audit", "pages that could not be read  1"), ("watch", "1 page that could not be read"), ("watch", "1 page that could not be read")):
            self.assertIn(line, self.cli(command, self.config, code=3))
        self.assertIn("The audit is incomplete.", self.cli("report", self.config, "--format", "json"))
        (self.base / "check/documents/damaged.docx").unlink()
        self.assertNotIn("could not be read", self.cli("watch", self.config, code=None))
        for command in ("audit", "watch"):
            self.assertNotIn("could not be read", self.cli(command, self.config))
        self.put("film.html", "<html><head><title>Film</title></head><body><video src='x'></video></body></html>")
        self.assertIn("1 page read in part", self.cli("watch", self.config))
        self.assertIn("Incomplete.", self.cli("audit", self.config, code=3))
        self.assertIn("The audit is incomplete.", self.cli("report", self.config, "--format", "json"))
        (self.base / "check/documents/film.html").unlink()
        self.cli("watch", self.config, code=None)
        self.assertNotIn("incomplete", self.cli("report", self.config, "--format", "json"))

    def test_a_part_of_a_page(self):
        self.put("page.html", "<html><head><title>Records</title></head><body><h1>Records</h1><p>About us.</p><object data='x'>Records are kept for 30 days.</object></body></html>")
        self.cli("snapshot", self.config)
        self.assertIn("(unsupported) content inside <object> was not inspected", self.cli("extract", self.config, code=3))
        self.assertIn("content inside <object>", self.cli("extract", self.config, code=3))
        found = self.run_json("audit", self.config, code=3)["result"]["state"]
        self.assertEqual((found["unread_pages"], found["partial_pages"]), (0, 1))
        self.assertRegex(self.cli("audit", self.config, code=3), r"pages read in part +1\n")
        self.assertIn("1 page read in part", self.cli("watch", self.config))

    def test_a_drawing(self):
        """A sign beside a word holds nothing to read. A drawing with words does, and nobody read them."""
        page = "<html><head><title>Records</title></head><body><h1>Records</h1><p>{} About us.</p></body></html>"
        for drawing, part in (("<svg viewBox='0 0 1 1'><style>path { fill: red }</style><path d='M0 0'/></svg>", 0), ("<svg><use href='#sign'/></svg>", 0),
                              ("<svg><g><text>30 days</text></g></svg>", 1), ("<svg><title>Kept for 30 days</title></svg>", 1), ("<svg><foreignObject><p>30 days</p></foreignObject></svg>", 1), ("<video src='x'></video>", 1)):
            with self.subTest(drawing):
                self.put("page.html", page.format(drawing))
                self.cli("snapshot", self.config)
                self.cli("extract", self.config, code=3 if part else 0)
                self.assertEqual(self.run_json("audit", self.config, code=None)["result"]["state"]["partial_pages"], part)

    def test_a_file_that_was_replaced_or_left_out_is_no_gap_any_more(self):
        self.put("page.md")
        self.put("other.rtf")
        self.cli("extract", self.config, code=3)
        (self.base / "check/documents/other.rtf").unlink()
        self.cli("snapshot", self.config)
        self.assertEqual(self.run_json("extract", self.config)["result"]["gaps"], [])
        self.put("other.rtf")
        text = self.config.read_text(encoding="utf-8")
        self.config.write_text(text.replace('role = "publication"', 'role = "publication"\nexclude = ["**/*.rtf"]'), encoding="utf-8")
        self.cli("snapshot", self.config)
        self.assertEqual(self.run_json("extract", self.config)["result"]["gaps"], [])

    def test_what_only_belongs_to_a_page_is_no_gap(self):
        self.put("page.md")
        for name in ("style.css", "script.js", "picture.svg", "data.json"):
            self.put(name, "{}")
        (self.base / "check/documents/photo.png").write_bytes(b"\x89PNG\r\n\x1a\n\0")
        self.cli("snapshot", self.config)
        found = self.run_json("extract", self.config)["result"]
        self.assertEqual((found["gaps"], found["unknown"]), ([], []))
        self.assertNotIn("unknown", self.cli("extract", self.config))

    def test_an_unknown_ending_is_told(self):
        self.put("page.md")
        for name in ("LICENSE", "notes.xyz"):
            self.put(name)
        self.cli("snapshot", self.config)
        for _ in range(2):
            self.assertEqual(self.run_json("extract", self.config)["result"]["unknown"], [{"source": "documents", "path": "LICENSE"}, {"source": "documents", "path": "notes.xyz"}])
        self.assertIn("Not looked at, because nobody knows their format: documents LICENSE, documents notes.xyz", self.cli("extract", self.config))
        for number in range(7):
            self.put(f"more{number}.xyz")
        self.cli("snapshot", self.config)
        self.assertIn("documents more3.xyz and 4 more", self.cli("extract", self.config))

    def test_a_readme_needs_no_ending(self):
        self.put("README")
        self.cli("snapshot", self.config)
        self.assertEqual(self.run_json("extract", self.config)["result"]["unknown"], [])
        self.assertEqual([s["path"] for s in self.run_json("statements", self.config)["result"]["statements"]], ["README"])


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
