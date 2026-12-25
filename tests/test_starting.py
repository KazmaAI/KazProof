"""The first minutes: a folder is made, documents are copied into it, and a result appears."""
from __future__ import annotations

from contextlib import redirect_stderr
from dataclasses import replace
from datetime import datetime, timezone
import io
import os
from pathlib import Path
import re
import sys
import time
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests")]

from kazproof.app import comparing
from kazproof.interfaces import progress
from kazproof.project import load_project
from kazproof.storage.store import LISTENERS, Store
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
        for command, line in (("audit", "pages that could not be read     1\nIncomplete: documents damaged.docx page (unreadable) the file is damaged"), ("watch", "1 page that could not be read"), ("watch", "1 page that could not be read")):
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

    def test_other_endings_of_markdown(self):
        for ending in ("markdown", "mdown", "mkd", "mkdn", "mdwn"):
            self.put(f"page.{ending}", f"# Keep\n\nThe {ending} is kept for 30 days.\n")
        self.cli("snapshot", self.config)
        self.assertEqual(self.run_json("extract", self.config)["result"]["unknown"], [])
        self.assertEqual(len(self.run_json("statements", self.config)["result"]["statements"]), 5)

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

    def test_pages_in_a_second_language(self):
        """Their folder says it, and a page beside it is not read in the wrong language without a word."""
        arabic = "# الإعادة\n\nيمكن للعملاء إعادة الطرد خلال 14 يومًا.\n"
        self.assertIn("Those in ar belong into the folder of that name inside. Everything else counts as en", self.cli("new", "both", "--governing", "--language", "en", "--language", "ar"))
        self.write("both/governing/terms.md", TWO.replace("14", "30"))
        self.write("both/documents/ar/returns.md", arabic)
        self.write("both/documents/last.ar.md", arabic)
        self.assertIn("at most 14 days", self.cli("compare", "both/project.toml", code=1))

        def rows() -> dict[str, str]:
            with Store.open(load_project(self.base / "both/project.toml").state, readonly=True) as store:
                return {x.path: x.language for x in store.heads("occurrence") if x.source == "source:documents" and x.state != "removed"}
        self.assertEqual(rows(), {"ar/returns.md": "ar", "last.ar.md": "ar"})
        self.write("both/documents/alone.md", arabic)
        self.assertIn("documents alone.md page (language) most of it is not written in the letters of en", self.cli("compare", "both/project.toml", code=3))
        self.assertIn("alone.md", self.cli("extract", "both/project.toml", code=3))
        self.cli("audit", "both/project.toml", code=3)
        text = (self.base / "both/project.toml").read_text(encoding="utf-8")
        (self.base / "both/project.toml").write_text(text.replace('"**/*.ar.*"]', '"**/*.ar.*", "alone.md"]'), encoding="utf-8")
        self.cli("compare", "both/project.toml", code=1)
        self.assertEqual(set(rows().values()), {"ar"})

    def test_a_page_in_another_language_lacks_nothing(self):
        """Read as English, a sentence with another figure finds no counterpart. That is no proof that the page does not speak of it."""
        same = "# الإرجاع\n\nيمكنك إرجاع المنتج خلال 30 يومًا بعد التوصيل.\n\nيمكن لعملاء الشركات إرجاع المنتج خلال 14 يومًا بعد التوصيل.\n\n"
        for language, kind in (("en", "uncovered"), ("ar", "conflict")):
            self.cli("new", language, "--governing", "--language", language)
            self.write(f"{language}/governing/rules.md", same + "تُدفع المبالغ المستردة خلال 8 أيام.\n")
            self.write(f"{language}/documents/page.md", same + "تُدفع المبالغ المستردة خلال يومين.\n")
            found = self.run_json("compare", f"{language}/project.toml", code=None)["result"]["totals"]["governing"]
            self.assertEqual((found.get("missing", 0), found[kind]), (0, 1), language)

    def test_the_place_for_the_words_of_the_project(self):
        """The example is a comment. Without the signs it is right."""
        self.cli("new", "one")
        self.assertNotIn("terms", (self.base / "one/project.toml").read_text(encoding="utf-8"))
        self.cli("new", "both", "--governing", "--language", "en", "--language", "ar", "--language", "fr")
        path = self.base / "both/project.toml"
        self.assertEqual(load_project(path).terms, ())
        text = path.read_text(encoding="utf-8")
        head, example = text.split("# [[terms]]\n")
        path.write_text(head + "[[terms]]\n" + example.replace("# ", ""), encoding="utf-8")
        term, = load_project(path).terms
        self.assertEqual((term.id, {k: list(v) for k, v in term.names.items()}), ("parcel", {"en": ["parcel", "parcels"], "ar": ["طرد", "طرود"], "fr": ["…"]}))

    def test_a_language_that_somebody_named_is_no_guess(self):
        """Other alphabets are told in both directions. A page with a few foreign words is as it should be, and so is one whose language is written down."""
        latin = "# Returns\n\nReturn a parcel within 14 days of its delivery.\n"
        self.cli("new", "one", "--language", "ar")
        self.write("one/documents/a.md", latin)
        self.assertIn("letters of ar", self.cli("compare", "one/project.toml", code=3))
        self.write("one/documents/a.md", "# FAQ\n\nHTTP API, JSON.\n")
        self.cli("compare", "one/project.toml")  # Too little to tell.
        self.write("one/documents/a.md", "# الإعادة\n\nيمكن للعملاء إعادة الطرد عبر Parcel Desk خلال 14 يومًا.\n")
        self.cli("compare", "one/project.toml")
        text = (self.base / "one/project.toml").read_text(encoding="utf-8")
        (self.base / "one/project.toml").write_text(text.replace('role = "publication"', 'role = "publication"\nlanguage = "ar"'), encoding="utf-8")
        self.write("one/documents/a.md", latin)
        self.cli("compare", "one/project.toml")
        self.cli("new", "other", "--language", "ru")
        self.write("other/documents/a.md", latin)
        self.cli("compare", "other/project.toml")

    def test_a_short_page_in_another_script_is_told_too(self):
        """One short sentence was too little to tell, so the page was read as English and nobody heard of it."""
        self.cli("new", "one")
        for text, told in (("# اتصل بنا\n\nنجيب خلال يومين.\n", (1, 1)), ("# Contact\n\nنجيب عبر Desk.\n", (1, 0)), ("# Contact\n\nاكتب to our office.\n", (0, 0)), ("# Contact\n\nWe answer.\n", (0, 0))):
            for language, told in zip(("", 'language = "en"'), told):
                config = self.base / "one/project.toml"
                config.write_text(re.sub(r'\nlanguage = "en"', "", config.read_text(encoding="utf-8")).replace('role = "publication"', f'role = "publication"\n{language}'.rstrip()), encoding="utf-8")
                self.write("one/documents/contact.md", text)
                found = self.run_json("compare", "one/project.toml", code=None)["diagnostics"]
                self.assertEqual([x["subject"] for x in found if x["reason"] == "language"], ["contact.md page"] * told, (text, language))

    def test_a_folder_without_pages_is_no_good_result(self):
        self.cli("new", "one")
        self.cli("new", "two", "--governing")
        said = self.cli("extract", "one/project.toml", code=3)
        self.assertIn("Nothing was captured yet, run kazproof snapshot first", said)
        self.assertIn("Incomplete: documents (no_page) it holds no page", self.cli("compare", "one/project.toml", code=3))
        self.assertIn("documents  it holds no page", self.cli("extract", "one/project.toml", code=3))
        said = self.cli("audit", "one/project.toml", code=3)
        self.assertTrue(said.rstrip().endswith("Nothing was examined, because no source holds a statement\nIncomplete."), said)
        self.write("two/governing/terms.md", TWO)
        said = self.cli("compare", "two/project.toml", code=3)
        self.assertIn("Incomplete: documents rule governing (no_statements) it holds no page", said)
        self.assertNotIn("Incomplete: governing", said)
        self.assertNotIn("extract", said)
        self.write("two/documents/empty.md", "# Only a title\n")
        self.assertIn("(no_statements) no statement was found on its pages", self.cli("compare", "two/project.toml", code=3))
        self.write("two/documents/page.md", TWO)
        self.cli("compare", "two/project.toml")

    def test_one_of_several_sources_without_pages(self):
        self.write("site/a.md", TWO)
        (self.base / "shop").mkdir()
        self.configure(source_toml("site"), source_toml("shop"))
        self.cli("init", self.config)
        self.assertIn("No page was found in shop", self.cli("compare", self.config))
        self.assertIn("shop  it holds no page", self.cli("extract", self.config))

    def test_a_person_who_waits_sees_that_the_work_goes_on(self):
        class Terminal(io.StringIO):
            def isatty(self) -> bool:
                return True

        self.cli("new", "one")
        self.cli("snapshot", "one/project.toml", code=None)
        project = load_project(Path("one/project.toml"))
        for screen, wanted in ((Terminal(), True), (io.StringIO(), False)):
            with self.subTest(wanted), redirect_stderr(screen), patch.object(progress, "FIRST", 0.02), progress.Progress(), Store.open(project.state, readonly=False) as store:
                with store.change("note", actor="rita", reason="Read \x1b[2Jpage") as change:
                    source = next(iter(store.heads("source")))
                    change.put(replace(source, rev=source.rev + 1))
                until = time.monotonic() + (20 if wanted else 0.3)
                while "the last one" not in screen.getvalue() and time.monotonic() < until:
                    time.sleep(0.01)
            said = screen.getvalue()
            self.assertEqual(bool(re.search(r"^kazproof: working for \d+ s, 1 step stored, the last one: Read \?\[2Jpage$", said, re.M)), wanted, said)
            self.assertNotIn("\x1b", said)
            time.sleep(0.1)
            self.assertEqual((screen.getvalue(), LISTENERS), (said, []), "nothing is told after the end")

    def test_a_short_command_tells_nothing_of_its_work(self):
        self.cli("new", "one")
        self.cli("compare", "one/project.toml", code=3)
        self.assertEqual(self.stderr, "")

    def test_an_error_message_cannot_steer_the_terminal(self):
        self.cli("new", "one")
        self.cli("snapshot", "one/project.toml", "--source", "he\x1b[2Jlp", code=2)
        self.assertIn("he?[2Jlp", self.stderr)
        self.assertNotIn("\x1b", self.stderr)
        with patch.object(comparing, "refresh", side_effect=RuntimeError("wrong \x1b[2J")):
            self.cli("compare", "one/project.toml", code=4)
        self.assertIn("internal failure, RuntimeError: wrong ?[2J", self.stderr)

    def test_the_answer_names_what_was_typed(self):
        """Its commands work in the same folder, and a mistake in a path can be seen."""
        self.cli("audit", "nowhere/project.toml", code=2)
        self.assertIn(f"there is no project file {Path('nowhere/project.toml')}. kazproof new", self.stderr)
        self.cli("audit", self.base / "nowhere/project.toml", code=2)
        self.assertIn("there is no project file project.toml in that folder", self.stderr)
        self.assertNotIn(str(self.base), self.stderr)
        self.cli("new", "my check", "--governing")
        self.write("my check/documents/a.md", TWO)
        self.write("my check/governing/a.md", TWO.replace("14", "30"))
        typed = Path("my check/project.toml")
        self.cli("compare", typed, code=1)
        self.cli("audit", typed, code=3)
        for name in ("next", "inbox"):
            self.assertIn(f'kazproof review accept "{typed}" comparison:', self.cli(name, typed))
        self.assertIn("Wrote 2 files to my check/reports/dashboard\n", self.cli("dashboard", typed))
        self.assertIn("Wrote 1 file to notes/new\n", self.cli("report", typed, "--format", "json", "--output", "notes/new"))

    def test_the_audit_names_what_it_could_not_read_and_what_waits(self):
        self.cli("new", "one", "--governing")
        self.write("one/governing/a.md", TWO.replace("14", "30"))
        self.write("one/documents/a.md", TWO)
        for number in range(12):
            (self.base / f"one/documents/bad{number:02}.md").write_bytes(b"caf\xe9 au lait")
        self.cli("compare", "one/project.toml", code=3)
        said = self.cli("audit", "one/project.toml", code=3)
        self.assertRegex(said, r"points to review in documents +1  \(conflict 1\)")
        self.assertIn("Incomplete: documents bad00.md page (unreadable) not valid utf-8 at byte 3", said)
        self.assertEqual((said.count("\nIncomplete: "), "2 more gaps in --json" in said), (10, True))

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
