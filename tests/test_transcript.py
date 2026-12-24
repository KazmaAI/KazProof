"""The text of files without lines: every part keeps its place, and nothing that was not read stays silent."""
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests")]

from kazproof.domain.errors import InvalidInput, UnsupportedSchema
from kazproof.domain.wire import canonical
from kazproof.extract import transcript as t
from kazproof.extract.transcript import Cell, Piece, Place, Scribe, Transcript


def said(*parts, where="p1"):
    return [Piece(x, Place(where)) for x in parts]


def cell(text, columns=1, rows=1):
    return Cell((Piece(text, Place(text)),), columns, rows)


class ScribeTests(unittest.TestCase):
    def setUp(self):
        self.scribe = Scribe("word", "1")

    def test_white_space_is_joined_as_on_a_page(self):
        """A break between two runs is one space, whether it stands at the end of one, at the start of the other or alone."""
        for parts in (("Keep ", "copies"), ("Keep", " copies"), ("Keep\n", "\t copies"), (" Keep", " ", "copies "), ("Keep", "\u00a0", "copies")):
            self.setUp()
            self.scribe.add("paragraph", said(*parts))
            self.assertEqual(self.scribe.done().text, "Keep copies", parts)
        self.setUp()
        self.scribe.add("paragraph", said("Ke", "ep"))
        self.assertEqual(self.scribe.done().text, "Keep")

    def test_nothing_is_written_for_an_empty_block_and_a_cell_keeps_its_column(self):
        self.assertFalse(self.scribe.add("paragraph", said(" ", "\x00", "\n")))
        self.scribe.table([[cell("Plan"), cell("Days")], [cell("Basic"), cell("")]])
        parts = self.scribe.done().parts
        self.assertEqual([(p.attrs["row"], p.attrs["column"], p.start == p.end) for p in parts], [(0, 0, False), (0, 1, False), (1, 0, False), (1, 1, True)])

    def test_code_keeps_its_lines(self):
        self.scribe.add("code", said("\nfor x in y:\r\n    print(x)\n", "\n"))
        self.scribe.add("paragraph", said("After"))
        found = self.scribe.done()
        self.assertEqual(found.text, "for x in y:\n    print(x)\nAfter")
        self.assertEqual([found.text[p.start:p.end] for p in found.parts], ["for x in y:\n    print(x)", "After"])

    def test_code_inside_a_sentence_is_known_by_its_range(self):
        self.scribe.add("paragraph", [Piece("Use ", Place("a")), Piece("--da", Place("a"), True), Piece("ys", Place("b"), True), Piece(" here", Place("a"))])
        part = self.scribe.done().parts[0]
        self.assertEqual([self.scribe.done().text[a:b] for a, b in part.codes], ["--days"])

    def test_control_characters_and_broken_letters_cannot_enter(self):
        self.scribe.add("paragraph", said("A\x00\x07\x9fB\ud800C\uffff"))
        found = self.scribe.done()
        self.assertEqual(found.text, "AB\ufffdC")
        self.assertEqual(Transcript.decode(found.encode()), found)

    def test_the_first_row_and_the_first_cell_name_a_value(self):
        self.scribe.table([[cell("Plan"), cell("Price")], [cell("Basic"), cell("5 EUR")]], caption=said("Prices"))
        parts = self.scribe.done().parts
        self.assertEqual([p.form for p in parts], ["caption", "cell", "cell", "cell", "cell"])
        self.assertEqual({k: parts[4].attrs[k] for k in ("row_name", "column_name", "header", "table")}, {"row_name": "Basic", "column_name": "Price", "header": False, "table": 1})
        self.assertEqual(parts[0].attrs, {"table": 1})

    def test_merged_headers_name_every_column_and_merged_rows_every_row(self):
        self.scribe.table([[cell("Plan", rows=2), cell("Price", columns=2), None], [None, cell("Month"), cell("Year")],
                           [cell("Basic", rows=2), cell("5"), cell("50")], [None, cell("6"), cell("60")]], headers=2)
        found = self.scribe.done()
        named = {found.text[p.start:p.end]: (p.attrs["row_name"], p.attrs["column_name"]) for p in found.parts if not p.attrs["header"]}
        self.assertEqual(named, {"Basic": ("Basic", "Plan"), "5": ("Basic", "Price \u203a Month"), "50": ("Basic", "Price \u203a Year"), "6": ("Basic", "Price \u203a Month"), "60": ("Basic", "Price \u203a Year")})
        self.assertEqual(found.problems, ())

    def test_a_merged_value_is_told(self):
        """It holds for two columns, and only one of them can be asked for."""
        self.scribe.table([[cell("Plan"), cell("Month"), cell("Year")], [cell("Basic"), cell("free", columns=2), None]])
        self.assertEqual([(p.reason, p.detail) for p in self.scribe.done().problems], [("unsupported", "1 merged cell in table 1 is named by the first row and column only")])

    def test_problems_have_a_limit_and_the_rest_is_counted(self):
        for number in range(t.PROBLEMS + 3):
            self.scribe.problem("malformed", f"part {number}")
        found = self.scribe.done()
        self.assertEqual((len(found.problems), found.left_out), (t.PROBLEMS, {"further problems": 3}))

    def test_a_file_that_holds_too_much_is_refused(self):
        longest, t.LONGEST = t.LONGEST, 10
        try:
            self.scribe.add("paragraph", said("12345"))
            with self.assertRaisesRegex(InvalidInput, "more than 10 characters"):
                self.scribe.add("paragraph", said("123456"))
        finally:
            t.LONGEST = longest


class PlaceTests(unittest.TestCase):
    def setUp(self):
        scribe = Scribe("pdf", "1", unit="page")
        scribe.heading(1, [Piece("Limits", Place("", 1, (72, 60, 120, 80)))])
        scribe.add("paragraph", [Piece("Copies are kept", Place("", 1, (72, 700, 200, 712), 96)), Piece(" for", Place("", 1, (72, 714, 90, 726), 91)), Piece(" 30 days", Place("", 2, (72, 60, 118, 72), 54)), Piece(".", Place("", 2, (118, 60, 120, 72)))])
        self.found = scribe.done(2)

    def area(self, words):
        at = self.found.text.index(words)
        return self.found.area(at, at + len(words))

    def test_words_lead_to_their_box_and_their_confidence(self):
        self.assertEqual(self.area("Copies"), t.Area(1, "box 72 700 200 712", 96))
        self.assertEqual(self.area("kept for"), t.Area(1, "box 72 700 200 726", 91))
        self.assertEqual(self.area("30 days"), t.Area(2, "box 72 60 118 72", 54))

    def test_a_sentence_across_two_pages_names_both(self):
        self.assertEqual(self.area("kept for 30 days."), t.Area(1, "box 72 700 200 726; page 2 box 72 60 120 72", 54))

    def test_a_range_without_a_place_says_nothing(self):
        self.assertEqual(self.found.area(6, 7), t.Area(None, "", None))
        self.assertEqual(Transcript("pdf", "1", "", (), ()).area(0, 0), t.Area(None, "", None))

    def test_many_places_are_counted(self):
        scribe = Scribe("word", "1")
        scribe.add("paragraph", [Piece(f"w{n} ", Place(f"p{n}")) for n in range(7)])
        self.assertEqual(scribe.done().area(0, 30).pointer, "p0; p1; p2; p3; and 3 more")

    def test_a_document_has_the_same_shape_as_a_page(self):
        document = self.found.document()
        self.assertEqual([(b.form, b.text, b.heading, b.attrs.get("page")) for b in document.blocks], [("heading", "Limits", (), 1), ("paragraph", "Copies are kept for 30 days.", ("Limits",), 1)])
        block = document.blocks[1]
        self.assertEqual(document.text.text[slice(*block.source(16, 22))], "for 30")
        self.assertEqual(document.unread(), [])
        self.assertEqual(document.where(block.start, block.end), "page 1 box 72 700 200 726; page 2 box 72 60 120 72")

    def test_a_problem_names_its_page(self):
        scribe = Scribe("pdf", "1", unit="page")
        scribe.add("paragraph", said("First"))
        scribe.problem("unsupported", "it holds only a picture", Place("", 2, (0, 0, 10, 10)))
        scribe.problem("malformed", "the list of pages is damaged")
        self.assertEqual([(p.status, p.attrs["place"], p.detail) for p in scribe.done(2).document().problems],
                         [("unsupported", "page 2 box 0 0 10 10", "it holds only a picture"), ("malformed", "the file", "the list of pages is damaged")])


class StorageTests(unittest.TestCase):
    def setUp(self):
        scribe = Scribe("sheet", "2", unit="")
        scribe.table([[cell("Plan"), cell("\u0627\u0644\u0645\u062f\u0629")], [cell("Basic"), cell("30")]])
        scribe.problem("unsupported", "a chart", Place("Prices!D4"))
        scribe.leave("hidden sheets", 2)
        self.found = scribe.done()

    def test_it_comes_back_as_it_was(self):
        self.assertEqual(Transcript.decode(self.found.encode()), self.found)
        self.assertEqual(Transcript.decode(self.found.encode()).encode(), self.found.encode())
        failed = Transcript.failure("pdf", "1", "it is protected by a password")
        self.assertEqual(Transcript.decode(failed.encode()), failed)

    def test_damaged_content_is_refused_and_never_half_read(self):
        def changed(**parts):
            return canonical({**json.loads(self.found.encode()), **parts}).encode()
        good = json.loads(self.found.encode())
        with self.assertRaises(UnsupportedSchema):
            Transcript.decode(changed(schema=2))
        for parts in ({"format": "other"}, {"text": 5}, {"text": "x"}, {"parts": [["cell", 0, 4]]}, {"parts": [["window", 0, 4, {}, []]]}, {"parts": [["heading", 0, 4, {}, []]]}, {"parts": good["parts"][::-1]},
                      {"places": [[0, 4, "a", 0, None, None]]}, {"places": [[0, 4, "a", None, [1, 2, 3], None]]}, {"places": [[0, 4, "a", None, None, 101]]}, {"places": [[4, 0, "a", None, None, None]]},
                      {"problems": [["unsupported", "x", 999, "", None, None, None]]}, {"left_out": {"x": -1}}, {"left_out": []}, {"pages": "3"}):
            with self.subTest(parts=parts), self.assertRaises(InvalidInput):
                Transcript.decode(changed(**parts))
        with self.assertRaises(InvalidInput):
            Transcript.decode(b"[]")


if __name__ == "__main__":
    unittest.main()
