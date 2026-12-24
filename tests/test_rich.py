"""Files without lines, such as PDFs, from the capture to the report: every place is one that a person finds in the file."""
from __future__ import annotations

import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests")]

from kazproof.app.capture import current_view
from kazproof.domain import records as r
from kazproof.extract.transcript import CERTAIN
from kazproof.project import load_project
from kazproof.sources.manifest import Manifest
from kazproof.storage.store import Store
from support.project import ProjectCase, source_toml
from support.rich import page, transcribed

KEEP = "Records are kept for 30 days."
GUIDE = ((1, "72 40 300 60", "", "h1", "Retention"), (1, "72 80 400 92", "", "p", KEEP), (2, "72 60 300 72", "", "p", "Exports are kept for 7 days."),
         (2, "72 100 160 112", "", "row", "Plan ; Days"), (2, "72 120 160 132", "", "row", "Basic ; 30"), (2, "0 0 612 792", "", "missing", "the picture has no text"), (2, "0 0 1 1", "", "left", "hidden layer"))
CLAIMS = '''schema = 1
[[selectors]]
id = "days"
source = "product"
path = "limits.json"
key = "days"
[[claims]]
id = "retention"
text = "Records are kept for 30 days."
subject = "retention"
operator = "eq"
value = 30
unit = "day"
evidence = ["days"]
[[claims.occurrences]]
id = "guide"
source = "help"
path = "guide.pdf"
'''


class RichCase(ProjectCase):
    def setUp(self):
        super().setUp()
        self.read("1")
        self.write("help/guide.pdf", page(*GUIDE))
        self.write("product/limits.json", '{"days": 30}')
        self.write("claims.toml", CLAIMS)
        self.configure(source_toml("help", extra='owner = "Docs"'), source_toml("product", role="behavior"),
                       rules='\n[[rules]]\nid = "retention"\nquestion = "behavior"\nwithin = "help"\nauthority = ["product"]\ntargets = ["help"]\nrequire_approval = false\n')
        self.cli("init", self.config)

    def read(self, version: str, say=str):
        change = transcribed(version, say)
        change.start()
        self.addCleanup(change.stop)

    @property
    def store(self) -> Store:
        store = Store.open(load_project(self.config).state, readonly=True)
        self.addCleanup(store.close)
        return store

    def entry(self, source: str = "source:help", path: str = "guide.pdf"):
        return current_view(self.store, source).entries[path]

    def extracted(self) -> dict:
        self.cli("snapshot", self.config)
        return self.result("extract", self.config, "--source", "help", code=None)

    def place(self) -> r.Occurrence:
        return next(x for x in self.store.heads("occurrence") if x.method == "authored")

    def answer(self) -> r.Decision:
        self.cli("audit", self.config, code=None)
        wanted = self.place().id
        return next(d for d in self.store.heads("decision") if r.split_ref(d.occurrence)[0] == wanted)


class CaptureTests(RichCase):
    def test_a_backup_holds_the_file_and_its_text(self):
        self.cli("snapshot", self.config)
        entry = self.entry()
        self.assertLessEqual({entry.blob, entry.transcript}, self.store.referenced_blobs())
        self.cli("workspace", "backup", self.config, self.base / "saved")
        self.assertTrue((self.base / "saved" / "blobs" / entry.transcript[:2] / entry.transcript[2:]).is_file())
        (self.base / ".kazproof" / "blobs" / entry.transcript[:2] / entry.transcript[2:]).unlink()
        self.assertIn(f"missing content {entry.transcript}", self.cli("workspace", "check", self.config, code=1))

    def test_the_text_is_read_once_and_kept(self):
        self.cli("snapshot", self.config)
        first = self.entry()
        self.assertTrue(first.transcript)
        self.assertEqual(first.content, first.transcript)
        again = self.result("snapshot", self.config)
        self.assertEqual([x["changed"] for x in again["sources"]], [False, False])
        calls = []
        self.read("1", lambda x: calls.append(x) or x)
        self.write("help/other.md", "# Other\n")
        self.cli("snapshot", self.config)
        self.assertEqual((calls, self.entry().transcript), ([], first.transcript))

    def test_another_version_of_the_reader_reads_again(self):
        self.cli("snapshot", self.config)
        first = self.entry()
        self.read("2", lambda x: x.replace("30", "14"))
        self.assertTrue(self.result("snapshot", self.config)["sources"][0]["changed"])
        now = self.entry()
        self.assertEqual(now.blob, first.blob)
        self.assertNotEqual(now.transcript, first.transcript)

    def test_a_file_that_cannot_be_read_is_a_gap_and_not_a_removal(self):
        self.extracted()
        self.write("help/guide.pdf", b"broken")
        found = self.extracted()
        self.assertIn("the pages are damaged", json.dumps(found))
        self.assertEqual({x["path"] for x in self.result("statements", self.config)["statements"]}, {"guide.pdf"}, "what was known before is not forgotten")

    def test_a_manifest_from_before_stays_the_same(self):
        self.cli("snapshot", self.config)
        store = self.store
        view = current_view(store, "source:product")
        self.assertNotIn(b"transcript", view.manifest.encode())
        self.assertNotIn("readers", view.manifest.policy)
        self.assertEqual(Manifest.decode(view.manifest.encode()), view.manifest)


class ReadTests(RichCase):
    """`kazproof read` shows a person what became of a file."""

    def test_parts_places_and_what_is_missing(self):
        self.write("help/guide.pdf", page(*GUIDE, (3, "1 2 3 4", 70, "p", "A blurred line.")))
        self.cli("snapshot", self.config)
        found = self.result("read", self.config, "help", "guide.pdf", code=3)
        self.assertEqual((found["reader"], found["version"], found["pages"], found["left_out"]), ("test-pages", "1", 3, {"hidden layer": 1}))
        self.assertEqual(found["problems"], [{"at": "page 2 box 0 0 612 792", "reason": "unsupported", "detail": "the picture has no text"}])
        self.assertEqual([(x["at"], x["form"], x["text"], x["under"], x.get("confidence")) for x in found["parts"]][1::6], [("page 1 box 72 80 400 92", "paragraph", KEEP, ["Retention"], None), ("page 3 box 1 2 3 4", "paragraph", "A blurred line.", ["Retention"], 70)])
        shown = self.cli("read", self.config, "help", "guide.pdf", "--limit", "2", code=3)
        for text in ("8 parts, read as test-pages, 3 pages", "not read: page 2 box 0 0 612 792: the picture has no text", "left out: 1 hidden layer", "1 part with characters that are not certain", "6 more, see --skip, --limit"):
            self.assertIn(text, shown)
        self.assertIn("page 3 box 1 2 3 4  paragraph  ?70%  A blurred line.", self.cli("read", self.config, "help", "guide.pdf", code=3))

    def test_other_files_and_wrong_names(self):
        self.write("help/a.md", "# Title\n\nSome [text](b.md).\n")
        self.write("help/broken.pdf", b"broken")
        self.cli("read", self.config, "help", "a.md", code=2)
        self.assertIn("was not captured yet", self.stderr)
        self.cli("snapshot", self.config)
        self.assertEqual([(x["at"], x["form"], x["text"]) for x in self.result("read", self.config, "help", "a.md")["parts"]], [("line 1", "heading", "Title"), ("line 3", "paragraph", "Some text.")])
        self.assertEqual([(x["at"], x["key"], x["text"]) for x in self.result("read", self.config, "product", "limits.json")["parts"]], [("line 1", "days", "30")])
        self.assertIn("not read: the pages are damaged", self.cli("read", self.config, "help", "broken.pdf", code=3))
        for more, said in ((("none", "a.md"), "unknown source"), (("help", "none.md"), "has no file none.md"), (("help", "a.md", "--limit", "0"), "--limit expected")):
            with self.subTest(said):
                self.cli("read", self.config, *more, code=2)
                self.assertIn(said, self.stderr)


class PlaceTests(RichCase):
    def test_statements_name_the_page_and_the_area(self):
        self.extracted()
        rows = {x["text"]: x for x in self.result("statements", self.config)["statements"]}
        self.assertEqual((rows[KEEP]["line"], rows[KEEP]["at"]), (None, "page 1 box 72 80 400 92"))
        self.assertEqual(rows["Exports are kept for 7 days."]["at"], "page 2 box 72 60 300 72")
        shown = self.cli("statements", self.config)
        self.assertIn("page 1 box 72 80 400 92  checkable", shown)
        self.assertNotRegex(shown, r"\bline\b")

    def test_what_was_not_read_is_told_with_its_place(self):
        found = json.dumps(self.extracted())
        self.assertIn("page 2 box 0 0 612 792", found)
        self.assertIn("the picture has no text", found)
        coverage = [x for x in self.store.heads("coverage") if x.path == "guide.pdf"]
        self.assertEqual([(g.subject, g.detail) for c in coverage for g in c.excluded if g.subject == "the file"], [("the file", "1 hidden layer")])

    def test_a_claim_is_found_followed_and_answered(self):
        self.cli("snapshot", self.config)
        self.cli("claims", self.config, self.base / "claims.toml")
        place = self.place().locator
        self.assertEqual((place.page, place.pointer, place.reader, place.line, place.start_line), (1, "box 72 80 400 92", "test-pages", None, 2))
        self.assertEqual(self.answer().verdict, "supported")
        self.write("help/guide.pdf", page((1, "72 40 300 60", "", "h1", "Retention"), (1, "72 80 400 92", "", "p", "Something new comes first."), (3, "80 90 410 102", "", "p", KEEP)))
        self.cli("snapshot", self.config)
        self.assertEqual(self.answer().verdict, "supported")
        self.assertEqual(self.place().locator.label(), "guide.pdf page 3 box 80 90 410 102")

    def test_a_claim_in_two_places_needs_a_page_and_not_a_line(self):
        self.write("help/guide.pdf", page(*GUIDE, (3, "72 80 400 92", "", "p", KEEP)))
        self.cli("snapshot", self.config)
        found = self.cli("claims", self.config, self.base / "claims.toml", code=None)
        self.assertIn("at page 1 box 72 80 400 92; page 3 box 72 80 400 92. Add page or heading", found)
        self.write("claims.toml", CLAIMS + "line = 2\n")
        self.assertIn("this file has no lines", self.cli("claims", self.config, self.base / "claims.toml", code=None))
        self.write("claims.toml", CLAIMS + "page = 3\n")
        self.cli("claims", self.config, self.base / "claims.toml")
        self.assertEqual(self.place().locator.page, 3)

    def test_evidence_in_a_file_without_lines(self):
        self.write("product/limits.pdf", page(*GUIDE))
        for key, wanted in (('form = "cell"\npath = "limits.pdf"\nkey = "Basic | Days"', "supported"), ('path = "limits.pdf"\nquote = "Records are kept for 30 days."', "supported"),
                            ('path = "limits.pdf"\nlines = [1, 2]', "insufficient")):
            with self.subTest(key):
                self.write("claims.toml", CLAIMS.replace('path = "limits.json"\nkey = "days"', key))
                self.cli("snapshot", self.config)
                self.cli("claims", self.config, self.base / "claims.toml", code=None)
                self.assertEqual(self.answer().verdict, wanted)
        self.assertIn("has no lines or bytes of text", json.dumps([list(e.limitations) for e in self.store.heads("evidence")]))

    def test_uncertain_characters_are_left_to_a_person(self):
        for confidence, wanted in ((CERTAIN, "supported"), (CERTAIN - 1, "insufficient")):
            with self.subTest(confidence):
                self.write("help/guide.pdf", page((1, "72 80 400 92", confidence, "p", KEEP)))
                self.cli("snapshot", self.config)
                self.cli("claims", self.config, self.base / "claims.toml")
                found = self.answer()
                self.assertEqual(found.verdict, wanted)
                self.assertEqual("compare it with the picture" in found.reason, wanted == "insufficient")
        self.write("help/guide.pdf", page(*GUIDE))
        self.write("product/limits.pdf", page((1, "72 80 400 92", 50, "p", KEEP)))
        self.write("claims.toml", CLAIMS.replace('path = "limits.json"\nkey = "days"', 'path = "limits.pdf"\nquote = "Records are kept for 30 days."'))
        self.cli("snapshot", self.config)
        self.cli("claims", self.config, self.base / "claims.toml")
        self.assertIn("recognized the evidence in a picture", self.answer().reason)
        self.assertIn("with a confidence of 50 percent", json.dumps([list(e.limitations) for e in self.store.heads("evidence")]))


if __name__ == "__main__":
    unittest.main()
