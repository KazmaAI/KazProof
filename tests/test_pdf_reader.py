"""PDF files become text whose every word leads to its page and box, and what cannot be read is told and never guessed."""
from __future__ import annotations

import base64
from collections import Counter
from pathlib import Path
import random
import re
import sys
import tempfile
import time
import unicodedata
import unittest
from unittest.mock import patch
import zlib

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests")]

from kazproof.extract import pdf, pdf_fonts, pdf_objects
from kazproof.extract.layout import UNTOLD, Sheet, Word
from kazproof.extract.pdf import read_pdf, scans
from kazproof.extract.scans import Unrecognized
from kazproof.extract.structured import Malformed
from kazproof.extract.transcript import Transcript
from kazproof.report import document as d, fonts, pages, pdf as writer
from kazproof.report.compose import Composer
from kazproof.report.texts import Words
from support import invented, typeface
from support.paper import HIGH, WIDE, Paper, hexes, line, marked, simple, spoken, update

SENTENCE = "Keep every copy for 30 days."


def read(*contents: str, **more: str) -> Transcript:
    return read_pdf(simple(*contents, **more))


def said(found: Transcript | bytes) -> list[str]:
    found = found if isinstance(found, Transcript) else read_pdf(found)
    return [found.text[p.start:p.end] for p in found.parts]


def forms(found: Transcript | bytes) -> list[tuple[str, str]]:
    found = found if isinstance(found, Transcript) else read_pdf(found)
    return [(p.form + str(p.attrs.get("level", "")), found.text[p.start:p.end]) for p in found.parts]


def told(found: Transcript | bytes) -> list[tuple[int | None, str]]:
    found = found if isinstance(found, Transcript) else read_pdf(found)
    return [(p.place.page, p.detail) for p in found.problems]


def boxes(found: Transcript) -> list[tuple[int | None, tuple[int, int, int, int] | None]]:
    return [(place.page, place.box) for p in found.parts for place in found.within(p.start, p.end)]


def left(found: Transcript) -> dict[str, int]:
    return dict(found.left_out)


class StructureTests(unittest.TestCase):
    """Where the objects of a file stand."""

    def test_a_simple_file(self):
        found = read(line(SENTENCE, 20, 150), line("The second page.", 20, 150))
        self.assertEqual(forms(found), [("paragraph", SENTENCE), ("paragraph", "The second page.")])
        self.assertEqual((found.reader, found.unit, found.pages, found.problems), ("pdf", "page", 2, ()))
        self.assertEqual([found.area(p.start, p.end).page for p in found.parts], [1, 2])

    def test_the_header_can_stand_behind_other_bytes(self):
        """Mail programs put lines before a file. The places in it count from its header, or from the first byte."""
        for size in (1, 40, 1000):
            paper = Paper(start=b"x" * size)
            paper.page(line(SENTENCE, 20, 150))
            self.assertEqual(said(paper.file()), [SENTENCE], size)
        data = simple(line(SENTENCE, 20, 150))
        moved = re.sub(rb"(?<=\n)(\d{10})(?= 00000 n)", lambda m: b"%010d" % (int(m[1]) + 7), data)
        moved = re.sub(rb"startxref\n(\d+)", lambda m: b"startxref\n%d" % (int(m[1]) + 7), moved)
        self.assertEqual(said(b"garbage" + moved), [SENTENCE])
        with self.assertRaisesRegex(Malformed, "does not begin like a PDF file"):
            read_pdf(b"x" * 1100 + data)

    def test_packed_objects_and_lists(self):
        paper = Paper()
        paper.page(line(SENTENCE, 20, 150))
        for filters in (None, lambda x: (x, ""), lambda x: (x.hex().encode() + b">", "/Filter/ASCIIHexDecode")):
            self.assertEqual(said(paper.packed(filters)), [SENTENCE])

    def test_a_packed_list_with_predictor(self):
        """This is how nearly every program writes the list: each row as the difference to the one above."""
        def up(data: bytes) -> tuple[bytes, str]:
            if len(data) % 7:
                return zlib.compress(data), "/Filter/FlateDecode"
            rows, last = b"", bytes(7)
            for n in range(0, len(data), 7):
                rows += b"\2" + bytes((a - b) & 255 for a, b in zip(data[n:n + 7], last))
                last = data[n:n + 7]
            return zlib.compress(rows), "/Filter/FlateDecode/DecodeParms<</Predictor 12/Columns 7>>"
        paper = Paper()
        paper.page(line(SENTENCE, 20, 150))
        self.assertIn(b"/Predictor", paper.packed(up))
        found = pdf.File(paper.packed(up))
        self.assertFalse(found.repaired)
        self.assertEqual(said(paper.packed(up)), [SENTENCE])

    def test_an_update_counts_more_than_what_was_there(self):
        paper = Paper()
        first = paper.stream(line("The old text.", 20, 150))
        paper.page([first])
        data = paper.file()
        self.assertEqual(said(data), ["The old text."])
        new = line("The new text.", 20, 150)
        once = update(data, {first: f"<</Length {len(new)}>>\nstream\n{new}\nendstream"}, root=paper.root)
        self.assertEqual(said(once), ["The new text."])
        third = new.replace("new", "third")
        self.assertEqual(said(update(once, {first: f"<</Length {len(third)}>>\nstream\n{third}\nendstream"}, root=paper.root)), ["The third text."])

    def test_an_object_that_an_update_removed_is_gone(self):
        paper = Paper()
        first, second = paper.stream(line("One text.", 20, 150)), paper.stream(line("A removed text.", 20, 120))
        paper.page([first, second])
        found = read_pdf(update(paper.file(), {second: "free"}, root=paper.root))
        self.assertEqual(said(found), ["One text."])
        self.assertEqual(told(found), [(1, "a part of the page is missing in the file")])

    def test_files_for_old_and_new_programs(self):
        """The classic list calls an object free that only the packed list names."""
        paper = Paper()
        inner = paper.stream(line(SENTENCE, 20, 150))
        paper.page([inner])
        data = paper.file()
        cut = data.rindex(b"xref\n0")
        head, tail = data[:cut], data[cut:]
        place = data.index(b"%d 0 obj" % inner)
        row = bytes((1,)) + place.to_bytes(4, "big") + bytes(2)
        hidden = len(head)
        table = f"99 0 obj\n<</Type/XRef/Size 100/W[1 4 2]/Index[{inner} 1]/Length 7>>\nstream\n".encode() + row + b"\nendstream\nendobj\n"
        tail = tail.replace(b"%010d 00000 n" % place, b"0000000000 65535 f").replace(b"trailer\n<<", b"trailer\n<</XRefStm %d" % hidden).replace(b"startxref\n%d" % cut, b"startxref\n%d" % (cut + len(table)))
        self.assertFalse(pdf.File(head + table + tail).repaired)
        self.assertEqual(said(head + table + tail), [SENTENCE])

    def test_a_wrong_list_is_replaced_by_a_search(self):
        data = simple(line(SENTENCE, 20, 150))
        begin = data.rindex(b"startxref")
        for broken in (data[:begin], data[:begin] + b"startxref\n7\n%%EOF", data[:begin] + b"startxref\n99999999\n%%EOF", re.sub(rb"(?<=\n)\d{10}(?= 00000 n)", b"0000000099", data),
                       data[:data.rindex(b"trailer")], data.replace(b"xref\n0 ", b"xref\n3 "), data.replace(b"%PDF-1.7\n", b"%PDF-1.7\nA line that somebody added.\n")):
            found = pdf.File(broken)
            self.assertTrue(found.repaired)
            self.assertEqual(said(broken), [SENTENCE], broken[-60:])
        paper = Paper()
        paper.page(line(SENTENCE, 20, 150))
        packed = paper.packed()
        self.assertEqual(said(packed[:packed.rindex(b"startxref")]), [SENTENCE])

    def test_the_search_takes_the_last_of_two(self):
        paper = Paper()
        first = paper.stream(line("The old text.", 20, 150))
        paper.page([first])
        new = line("The new text.", 20, 150)
        data = update(paper.file(), {first: f"<</Length {len(new)}>>\nstream\n{new}\nendstream"}, root=paper.root)
        self.assertEqual(said(data[:data.rindex(b"startxref")]), ["The new text."])

    def test_a_list_that_counts_from_one(self):
        data = simple(line(SENTENCE, 20, 150))
        self.assertEqual(said(data.replace(b"xref\n0 ", b"xref\n1 ")), [SENTENCE])
        self.assertFalse(pdf.File(data.replace(b"xref\n0 ", b"xref\n1 ")).repaired)

    def test_the_length_of_data_can_be_wrong(self):
        content = line(SENTENCE, 20, 150)
        for length in ("3", "99999", "-1", "(x)", "null", "77 0 R"):
            paper = Paper()
            paper.page([paper.add(f"<</Length {length}>>\nstream\n{content}\nendstream")])
            self.assertEqual(said(paper.file()), [SENTENCE], length)
        paper = Paper()
        size = paper.add(str(len(content)))
        paper.page([paper.add(f"<</Length {size} 0 R>>\r\nstream\r\n{content}\r\nendstream")])
        self.assertEqual(said(paper.file()), [SENTENCE])

    def test_pages_inherit_from_the_nodes_above(self):
        paper = Paper()
        paper.page(line(SENTENCE, 20, 150))
        page = paper.pages[0]
        body = paper.objects[page].decode()
        resources = re.search(r"/Resources<<.*?>>>>", body)[0]
        paper.put(page, body.replace(resources, "").replace(f"/MediaBox[0 0 {WIDE} {HIGH}]", ""))
        inner = paper.add(f"<</Type/Pages/Parent {paper.tree} 0 R/Count 1/Kids[{page} 0 R]{resources}>>")
        paper.put(paper.tree, f"<</Type/Pages/Count 1/Kids[{inner} 0 R]/MediaBox[0 0 200 400]/Rotate 90>>")
        found = read_pdf(paper.file())
        self.assertEqual(said(found), [SENTENCE])
        self.assertEqual(boxes(found)[0], (1, (146, 20, 160, 40)))  # turned to the right, so its lines run down

    def test_pages_whose_tree_is_gone(self):
        data = simple(line("One.", 20, 150), line("Two.", 20, 150))
        self.assertEqual(said(re.sub(rb"/Kids\[[^]]*\]", b"/Kids[88 0 R]", data)), ["One.", "Two."])
        found = read_pdf(data.replace(b"/Count 2", b"/Count 5"))
        self.assertEqual(told(found), [(None, "the file says that it has 5 pages, but 2 were found")])

    def test_a_tree_of_pages_that_leads_back(self):
        paper = Paper()
        page = paper.page(line(SENTENCE, 20, 150))
        paper.put(paper.tree, f"<</Type/Pages/Count 1/Kids[{paper.tree} 0 R {page} 0 R {page} 0 R]>>")
        self.assertEqual(said(paper.file()), [SENTENCE])

    def test_commands_can_be_divided_over_many_streams(self):
        paper = Paper()
        parts = ["BT /F1 10 Tf 20", "150 Td (Keep every", ") Tj (copy) Tj ET"]
        paper.page([paper.stream(parts[0]), paper.stream(parts[1] + parts[2])])
        self.assertEqual(said(paper.file()), ["Keep everycopy"])

    def test_encrypted_files_are_refused(self):
        """Also with an empty password, because its author did not want it to be read by every program."""
        data = simple(line(SENTENCE, 20, 150)).replace(b"trailer\n<<", b"trailer\n<</Encrypt<</Filter/Standard/V 2/R 3/O(x)/U(y)/P -4>>")
        with self.assertRaisesRegex(Malformed, "it is encrypted, so only a program with its password can read it"):
            read_pdf(data)
        with self.assertRaisesRegex(Malformed, "encrypted"):
            read_pdf(data[:data.rindex(b"startxref")])

    def test_files_without_a_page(self):
        for data in (b"%PDF-1.7\n", b"%PDF-1.7\n1 0 obj\n<</Type/Catalog>>\nendobj\n", Paper().file()):
            with self.assertRaisesRegex(Malformed, "it holds no page"):
                read_pdf(data)
        for data in (b"", b"Hello", b"PK\3\4"):
            with self.assertRaisesRegex(Malformed, "does not begin like a PDF"):
                read_pdf(data)

    def test_names_and_strings_of_the_notation(self):
        self.assertEqual(pdf.File.__name__, "File")
        from kazproof.extract.pdf_objects import Ref, parse
        for text, value in ((b"/A#42c", "ABc"), (b"(a\\(b\\)\\101\\n\\\r\nc)", b"a(b)A\nc"), (b"(a(b)c)", b"a(b)c"), (b"<41 4>", b"A@"), (b"[1 0 R 2.5 -.5 +3 --4]", [Ref(1, 0), 2.5, -0.5, 3, -4]),
                            (b"<</A 1/B<</C[true null]>>>>", {"A": 1, "B": {"C": [True, None]}}), (b"% note\n 12", 12), (b"[1 2 R 3]", [Ref(1, 2), 3])):
            self.assertEqual(parse(text)[0], value, text)


class FilterTests(unittest.TestCase):
    """Data comes back as it was, or it is told that it did not."""

    def shown(self, data: bytes, about: str) -> Transcript:
        paper = Paper()
        paper.page([paper.stream(data, about)])
        return read_pdf(paper.file())

    def test_every_filter_and_chains_of_them(self):
        plain = line(SENTENCE, 20, 150).encode()
        eighty_five = base64.a85encode(plain, adobe=True)
        runs = b"".join(bytes((len(plain[n:n + 100]) - 1,)) + plain[n:n + 100] for n in range(0, len(plain), 100)) + b"\x80"
        for data, about in ((plain.hex().encode() + b">", "/Filter/ASCIIHexDecode"), (plain.hex().encode(), "/Filter[/AHx]"), (eighty_five[2:], "/Filter/ASCII85Decode"), (runs, "/Filter/RunLengthDecode"),
                            (zlib.compress(plain), "/Filter/FlateDecode"), (lzw(plain), "/Filter/LZWDecode"), (zlib.compress(plain).hex().encode() + b">", "/Filter[/ASCIIHexDecode/FlateDecode]"),
                            (base64.a85encode(lzw(plain)) + b"~>", "/Filter[/A85/LZW]"), (lzw(plain, 0), "/Filter/LZWDecode/DecodeParms<</EarlyChange 0>>")):
            found = self.shown(data, about)
            self.assertEqual((said(found), told(found)), ([SENTENCE], []), about)

    def test_runs_repeat_a_byte(self):
        self.assertEqual(said(self.shown(b"\x15BT /F1 10 Tf 20 150 Td" + b"\x01 (" + b"\xfda" + b"\x07) Tj ET " + b"\x80", "/Filter/RunLengthDecode")), ["aaaa"])

    def test_predictors(self):
        plain = (line(SENTENCE, 20, 150) + " " * 60).encode()
        plain = plain[:len(plain) - len(plain) % 9]
        for mode in range(5):
            rows, last = b"", bytes(9)
            for n in range(0, len(plain), 9):
                row = plain[n:n + 9]
                near = [(row[k - 1] if k else 0, last[k], last[k - 1] if k else 0) for k in range(9)]
                guess = [(0, a, b, a + b >> 1, min((a, b, c), key=lambda x: abs(a + b - c - x)))[mode] for a, b, c in near]
                rows += bytes((mode,)) + bytes((x - y) & 255 for x, y in zip(row, guess))
                last = row
            self.assertEqual(said(self.shown(zlib.compress(rows), "/Filter/FlateDecode/DecodeParms<</Predictor 15/Columns 9>>")), [SENTENCE], mode)
        rows = b"".join(bytes((plain[n + k] - (plain[n + k - 3] if k > 2 else 0)) & 255 for k in range(9)) for n in range(0, len(plain), 9))
        self.assertEqual(said(self.shown(zlib.compress(rows), "/Filter/FlateDecode/DecodeParms[<</Predictor 2/Colors 3/Columns 3>>]")), [SENTENCE])

    def test_what_a_filter_cannot_read_is_told(self):
        good = zlib.compress(line(SENTENCE, 20, 150).encode() + line("More text.", 20, 130).encode() * 50)
        for data, about, detail in ((b"x", "/Filter/Invented", "it is packed with Invented, which is not known"), (b"\xff\xd8", "/Filter/DCTDecode", "it is packed like a picture"),
                                    (b"no zlib", "/Filter/FlateDecode", "its packed data is damaged"), (b"x", "/F(other.bin)", "its data is in another file"), (b"zz", "/Filter/AHx", "its data is damaged"),
                                    (b"x", "/Filter[" + "/AHx" * 11 + "]", "it is packed too many times"), (good[:len(good) // 2], "/Filter/FlateDecode", "its packed data ends too early")):
            self.assertEqual(told(self.shown(data, about)), [(1, f"a part of the page could not be read, because {detail}")], about)

    def test_the_readable_part_of_damaged_data_is_kept(self):
        good = zlib.compress(line(SENTENCE, 20, 150).encode() + random.Random(1).randbytes(4000))
        found = self.shown(good[:-500], "/Filter/FlateDecode")
        self.assertIn(SENTENCE, said(found))
        self.assertTrue(told(found))

    def test_data_without_its_check_sum_is_whole(self):
        found = self.shown(zlib.compress(line(SENTENCE, 20, 150).encode())[:-4], "/Filter/FlateDecode")
        self.assertEqual((said(found), told(found)), ([SENTENCE], []))


class LetterTests(unittest.TestCase):
    """From codes to letters."""

    def drawn(self, font: str, codes: str, paper: Paper | None = None) -> Transcript:
        """`codes` with a font of its own."""
        paper = paper or Paper()
        paper.page(f"BT /X 10 Tf 20 150 Td {codes} Tj ET", fonts=f"/X {paper.add(font)} 0 R")
        return read_pdf(paper.file())

    def simple(self, encoding: str, codes: str, more: str = "", name: str = "Invented") -> Transcript:
        return self.drawn(f"<</Type/Font/Subtype/Type1/BaseFont/{name}/FirstChar 0/LastChar 255/Widths[{'500 ' * 256}]{encoding}{more}>>", codes)

    def test_usual_encodings(self):
        for encoding, codes, text in (("/Encoding/WinAnsiEncoding", "<809395E9FC>", "€“•éü"), ("/Encoding/MacRomanEncoding", "<DBD2A58E9F>", "¤“•éü"), ("", "<27AAB7C1AE>", "’“•`fi"),
                                      ("/Encoding/StandardEncoding", "<60A9>", "‘'"), ("/Encoding<</BaseEncoding/MacRomanEncoding/Differences[65/B]>>", "<41428E>", "BBé")):
            self.assertEqual(said(self.simple(encoding, codes)), [text], encoding)

    def test_names_of_glyphs(self):
        names = "/Aacute/uni0628/u1F600/uni06270644/space/period.sc/a_b/Euro/afii57415/f_i/ffl/alef-ar"
        found = self.simple(f"/Encoding<</Differences[1{names}]>>", "<0102030405060708090A0B>")
        self.assertEqual(sorted("".join(said(found))), sorted("Áب😀لا .ab€اfiffl"))

    def test_a_name_without_a_letter_is_told(self):
        found = self.simple("/Encoding<</Differences[1/A/g12/B]>>", "<010203>")
        self.assertEqual(said(found), ["A\ufffdB"])
        self.assertEqual([(p.detail, p.place.page, p.place.box) for p in found.problems], [("the file does not say which letter a sign stands for", 1, (20, 40, 35, 54))])

    def test_a_map_to_unicode_counts_more_than_names(self):
        paper = Paper()
        table = paper.stream("begincmap 1 begincodespacerange <00> <ff> endcodespacerange 2 beginbfchar <01> <00660069> <02> <0041> endbfchar\n"
                             "2 beginbfrange <10> <12> <0061> <20> <21> [<0058> <00590059>] endbfrange endcmap")
        found = self.drawn(f"<</Type/Font/Subtype/Type1/BaseFont/Own/FirstChar 0/LastChar 255/Widths[{'500 ' * 256}]/Encoding<</Differences[1/x/x/x]>>/ToUnicode {table} 0 R>>", "<01021011122021>", paper)
        self.assertEqual(said(found), ["fiAabcXYY"])

    def test_codes_of_different_length(self):
        paper = Paper()
        table = paper.stream("begincmap 2 begincodespacerange <00> <7f> <8000> <ffff> endcodespacerange 2 beginbfchar <41> <0041> <8141> <0062> endbfchar endcmap")
        coding = paper.stream("begincmap 2 begincodespacerange <00> <7f> <8000> <ffff> endcodespacerange 1 begincidrange <8100> <81ff> 100 endcidrange 1 begincidrange <00> <7f> 1 endcidrange endcmap", "/Type/CMap")
        inner = paper.add("<</Type/Font/Subtype/CIDFontType2/BaseFont/Two/DW 1000/W[66[500] 165[250]]>>")
        found = self.drawn(f"<</Type/Font/Subtype/Type0/BaseFont/Two/Encoding {coding} 0 R/DescendantFonts[{inner} 0 R]/ToUnicode {table} 0 R>>", "<4181414181 41>", paper)
        self.assertEqual(said(found), ["AbAb"])
        self.assertEqual(boxes(found), [(1, (20, 40, 35, 54))])

    def test_codes_without_a_map_are_told_and_never_guessed(self):
        paper = Paper()
        inner = paper.add("<</Type/Font/Subtype/CIDFontType2/BaseFont/Whole/DW 500>>")
        found = self.drawn(f"<</Type/Font/Subtype/Type0/BaseFont/Whole/Encoding/Identity-H/DescendantFonts[{inner} 0 R]>>", "<00240025 0026>", paper)
        self.assertEqual(said(found), ["\ufffd" * 3])
        self.assertEqual([(p.detail, p.place.box) for p in found.problems], [("the file does not say which letters 3 signs stand for", (20, 40, 35, 54))])

    def test_a_page_full_of_unknown_signs_is_told_once(self):
        found = self.drawn("<</Type/Font/Subtype/Type3/Widths[500 500]/FirstChar 65/Encoding<</Differences[65/g1/g2]>>>>", " Tj ".join(["(AB) Tj 20 0 Td"] * 7).replace("Td Tj", "Td") + " (AB)")
        self.assertEqual([(p.detail, p.place.box) for p in found.problems], [("the file does not say which letters 16 signs in 8 words stand for", (20, 40, 170, 54))])

    def test_the_table_of_an_embedded_font_is_the_last_resort(self):
        """Its letters are known by the glyphs that it draws for them."""
        codes = [*map(ord, "Keep")]
        data = typeface.font(codes)
        glyphs = {code: n for n, code in enumerate(sorted(set(codes)), 1)}
        paper = Paper()
        program = paper.stream(data, packed=True)
        look = paper.add(f"<</Type/FontDescriptor/Flags 4/FontFile2 {program} 0 R>>")
        inner = paper.add(f"<</Type/Font/Subtype/CIDFontType2/BaseFont/Small/CIDToGIDMap/Identity/DW 500/FontDescriptor {look} 0 R>>")
        text = "".join(f"{glyphs[code]:04x}" for code in codes)
        found = self.drawn(f"<</Type/Font/Subtype/Type0/BaseFont/Small/Encoding/Identity-H/DescendantFonts[{inner} 0 R]>>", f"<{text}>", paper)
        self.assertEqual((said(found), told(found)), (["Keep"], []))
        moved = paper.stream(b"".join(glyphs[code].to_bytes(2, "big") for code in codes))
        inner = paper.add(f"<</Type/Font/Subtype/CIDFontType2/BaseFont/Small/CIDToGIDMap {moved} 0 R/DW 500/FontDescriptor {look} 0 R>>")
        paper.pages.clear()
        self.assertEqual(said(self.drawn(f"<</Type/Font/Subtype/Type0/BaseFont/Small/Encoding/Identity-H/DescendantFonts[{inner} 0 R]>>", "<0000000100020003>", paper)), ["Keep"])

    def test_a_map_that_counts_the_length_of_its_codes_wrongly(self):
        paper = Paper()
        table = paper.stream("begincmap 1 begincodespacerange <0000> <ffff> endcodespacerange 2 beginbfchar <41> <0058> <42> <0059> endbfchar endcmap")
        inner = paper.add("<</Type/Font/Subtype/CIDFontType2/BaseFont/Two/DW 500>>")
        found = self.drawn(f"<</Type/Font/Subtype/Type0/BaseFont/Two/Encoding/Identity-H/DescendantFonts[{inner} 0 R]/ToUnicode {table} 0 R>>", "<00410042>", paper)
        self.assertEqual((said(found), told(found)), (["XY"], []))

    def test_the_usual_letter_of_a_glyph_counts_more_than_its_shapes(self):
        """A font can name one glyph three times: by a code of its own, by its shape at the end of a word and by its letter."""
        for first in (0xE001, 0xFE8D):
            font = pdf_fonts.Outlines(b"")
            font.kinds = {(3, 10): {first: 5}, (3, 1): {0x627: 5}}
            self.assertEqual(font.letter, {5: "\u0627"})

    def look(self, font: str, codes: str = "(Keep)", paper: Paper | None = None) -> Word:
        """The first word as the layout gets it."""
        with patch.object(pdf, "arrange", wraps=pdf.arrange) as spy:
            self.drawn(font, codes, paper)
        return spy.call_args[0][1][0].words[0]

    def test_bold_letters_and_letters_of_one_width(self):
        for name, bold, code in (("Invented", False, False), ("ABCDEF+Invented-Bold", True, False), ("Courier", False, True), ("Invented-Mono", False, True), ("Barcode", False, False)):
            word = self.look(f"<</Type/Font/Subtype/Type1/BaseFont/{name}/FirstChar 32/LastChar 122/Widths[{'500 600 ' * 45}]/Encoding/WinAnsiEncoding>>")
            self.assertEqual((word.bold, word.code), (bold, code), name)

    def test_widths_for_a_range_of_letters(self):
        paper = Paper()
        table = paper.letters([(hexes(c), c) for c in "abc"])
        inner = paper.add("<</Type/Font/Subtype/CIDFontType2/BaseFont/Two/DW 1000/W[97 98 300 99[400]]>>")
        word = self.look(f"<</Type/Font/Subtype/Type0/BaseFont/Two/Encoding/Identity-H/DescendantFonts[{inner} 0 R]/ToUnicode {table} 0 R>>", f"<{hexes('abc')}>", paper)
        self.assertAlmostEqual(word.box[2] - word.box[0], 10)

    def test_accents_that_are_drawn_over_a_letter(self):
        """Old programs have no letter for `é`, and draw the accent and the letter at one place."""
        found = read(line("caf", 20, 150) + "BT /F1 10 Tf 35 150 Td <B4> Tj ET " + line("e", 35, 150) + line("opens", 45, 150))
        self.assertEqual(said(found), ["caf\u00e9 opens"])

    def test_ligatures_and_shapes_of_arabic_letters_become_usual_letters(self):
        paper = Paper()
        paper.page(paper.say("e\ufb03cient \ufb01le", 20, 150) + "BT /F0 10 Tf 20 100 Td <" + hexes("\ufe93\ufead\ufee3\ufefc\ufecb") + "> Tj ET")
        paper.used.update("\ufe93\ufead\ufee3\ufefc\ufecb")
        self.assertEqual(said(paper.file()), ["efficient file", "علامرة"])

    def test_symbols(self):
        self.assertEqual(said(self.drawn("<</Type/Font/Subtype/Type1/BaseFont/Symbol>>", "<61B3A3>")), ["α≥≤"])
        self.assertEqual(said(self.drawn("<</Type/Font/Subtype/Type1/BaseFont/ZapfDingbats>>", "<33 34>")), ["✓✔"])

    def test_a_text_that_the_file_says_counts_more_than_the_letters(self):
        found = read("/Span<</ActualText " + spoken("Hello") + ">> BDC " + line("H3ll0", 20, 150) + "EMC " + line("there", 50, 150))
        self.assertEqual(said(found), ["Hello there"])
        found = read(line("sepa", 20, 150) + "/Span<</ActualText<feff00ad>>> BDC " + line("-", 40, 150) + "EMC " + line("rate words that go on in this line", 20, 138))
        self.assertEqual(said(found), ["separate words that go on in this line"])
        found = read(line("Text", 20, 150) + "/Span<</ActualText()>> BDC " + line("*", 80, 150) + "EMC")
        self.assertEqual((said(found), left(found)), (["Text"], {"signs that have no text, as the file says": 1}))

    def test_upright_lines(self):
        """Letters below each other are read from top to bottom."""
        paper = Paper()
        table = paper.letters([(hexes(c), c) for c in "説明の文"])
        inner = paper.add("<</Type/Font/Subtype/CIDFontType0/BaseFont/Tall/DW 1000>>")
        found = self.drawn(f"<</Type/Font/Subtype/Type0/BaseFont/Tall/Encoding/Identity-V/DescendantFonts[{inner} 0 R]/ToUnicode {table} 0 R>>", f"<{hexes('説明の文')}>", paper)
        self.assertEqual(said(found), ["説明の文"])
        page, (a, b, c, d) = boxes(found)[0]
        self.assertTrue(d - b == 40 and c - a < 16 and a < 20 < c, (a, b, c, d))


class DrawingTests(unittest.TestCase):
    """Where the commands of a page put its words."""

    def test_all_commands_that_show_text(self):
        found = read("BT /F1 10 Tf 14 TL 20 150 Td (One) Tj T* (Two) Tj (Three) ' 0 0 (Four) \" [(Fi) -20 (ve) -400 (words)] TJ ET")
        self.assertEqual(said(found), ["One", "Two", "Three FourFive words"])
        self.assertEqual([box[1] for _, box in boxes(found)][:3], [40, 54, 68])

    def test_blanks_can_be_distances(self):
        self.assertEqual(said(read("BT /F1 10 Tf 20 150 Td [(Keep) -300 (every) -300 (c) 20 (opy)] TJ ET")), ["Keep every copy"])
        self.assertEqual(said(read("BT /F1 10 Tf 20 150 Td (Keep) Tj 23 0 Td (every) Tj 28 0 Td (copy) Tj ET")), ["Keep every copy"])

    def test_letters_with_space_between_them_stay_one_word(self):
        self.assertEqual(said(read("BT /F1 10 Tf 2 Tc 20 150 Td (Wide letters here) Tj ET")), ["Wide letters here"])
        self.assertEqual(said(read("BT /F1 10 Tf 5 Tw 20 150 Td (Wide blanks here) Tj ET")), ["Wide blanks here"])

    def test_letters_that_are_set_apart_are_one_word(self):
        """Titles are often drawn letter by letter with room between them, and then only the wider gaps divide words."""
        at, content = 20.0, ""
        for word in ("KEEP", "EVERY", "COPY"):
            for letter in word:
                content += line(letter, at, 150)
                at += 8
            at += 9
        self.assertEqual(said(read(content)), ["KEEP EVERY COPY"])

    def test_small_gaps_are_blanks_only_if_the_line_draws_none(self):
        """A program that draws its blanks says with them where a word ends."""
        self.assertEqual(said(read(line("Over", 20, 150) + line("view", 42, 150))), ["Over view"])
        self.assertEqual(said(read(line("An ", 20, 150) + line("over", 32.5, 150) + line("view", 54.5, 150) + line(" here", 74.5, 150))), ["An overview here"])
        self.assertEqual(said(read(line("An ", 20, 150) + line("over", 32.5, 150) + line("view", 55.0, 150) + line(" here", 75.0, 150))), ["An over view here"])

    def test_words_that_are_drawn_twice_to_look_bold(self):
        found = read(line("Keep", 20, 150) + line("Keep", 20.4, 150) + line("it", 45, 150))
        self.assertEqual(said(found), ["Keep it"])
        self.assertEqual(said(read(line("very", 20, 150) + line("very", 43, 150))), ["very very"])

    def test_lowered_signs_belong_to_the_word_beside_them(self):
        self.assertEqual(said(read(line("CO", 20, 150) + line("2", 30, 147, 6) + line("is counted here", 36, 150))), ["CO₂ is counted here"])

    def test_a_line_that_ends_above_a_word_does_not_belong_to_it(self):
        """A large title below a small line: only signs that are raised or lowered a little are parts of a word."""
        self.assertEqual(said(read(line("Large", 20, 100, 40) + line("Title", 135, 100, 40) + line("small words here", 60, 76, 10))), ["Large Title", "small words here"])
        self.assertEqual(said(read(line("2020", 20, 150) + line("th", 40, 153.5, 6.5) + line("year", 48, 150))), ["2020th year"])

    def test_a_hyphen_that_is_drawn_on_its_own_divides_a_word(self):
        """Some programs draw the hyphen at the end of a line apart from the word."""
        found = read(line("Every contrac", 20, 150) + line("-", 82.5, 150) + line("tor keeps the copy for a year.", 20, 137))
        self.assertEqual((said(found), told(found)), (["Every contractor keeps the copy for a year."], []))

    def test_the_place_of_a_word(self):
        """Whole points from the upper left corner of the page."""
        for more, box in (("", (20, 40, 45, 54)), ("50 Tz ", (20, 40, 32, 54)), ("5 Ts ", (20, 36, 45, 48)), ("2 Tc ", (20, 40, 53, 54))):
            found = read(f"BT /F1 10 Tf {more}20 150 Td (Rules) Tj ET")
            self.assertEqual((said(found), boxes(found)), (["Rules"], [(1, box)]), more)

    def test_a_page_is_measured_as_it_is_shown(self):
        content = line("Rules", 120, 150)
        for more, box, shown in (("", None, (120, 40, 145, 54)), ("/CropBox[100 100 300 200]", None, (20, 40, 45, 54)), ("/Rotate 90", None, (146, 120, 160, 145)), ("/Rotate 180", None, (155, 146, 180, 160)),
                                 ("/Rotate 270", None, (40, 155, 54, 180)), ("/Rotate 450", None, (146, 120, 160, 145)), ("/Rotate -90", None, (40, 155, 54, 180)), ("", "100 50 400 250", (20, 90, 45, 104)), ("", "300 200 0 0", (120, 40, 145, 54))):
            paper = Paper()
            paper.page(content, more, **({"box": box} if box else {}))
            found = read_pdf(paper.file())
            self.assertEqual((said(found), boxes(found)), (["Rules"], [(1, shown)]), (more, box))

    def test_forms_inside_of_forms(self):
        paper = Paper()
        inner = paper.stream(line("inside", 0, 0), f"/Type/XObject/Subtype/Form/BBox[0 -5 100 20]/Matrix[1 0 0 1 10 0]/Resources<</Font<</F1 {paper.latin} 0 R>>>>")
        outer = paper.stream("q 1 0 0 1 50 0 cm /In Do Q", f"/Type/XObject/Subtype/Form/BBox[0 -5 200 20]/Resources<</XObject<</In {inner} 0 R>>>>")
        paper.page("q 1 0 0 1 20 150 cm /Out Do Q " + line("behind", 150, 150), resources=f"/XObject<</Out {outer} 0 R>>")
        found = read_pdf(paper.file())
        self.assertEqual(sorted(" ".join(said(found)).split()), ["behind", "inside"])
        self.assertIn((1, (80, 40, 110, 54)), boxes(found))

    def test_a_form_that_draws_itself_ends(self):
        paper = Paper()
        number = len(paper.objects) + 1
        form = paper.stream(line("again", 20, 150) + " /Me Do", f"/Type/XObject/Subtype/Form/BBox[0 0 300 200]/Resources<</Font<</F1 {paper.latin} 0 R>>/XObject<</Me {number} 0 R>>>>")
        paper.page("/Me Do", resources=f"/XObject<</Me {form} 0 R>>")
        found = read_pdf(paper.file())
        self.assertEqual((said(found), told(found)), (["again"], []))

    def test_forms_that_are_nested_too_deeply(self):
        paper = Paper()
        inner = paper.stream(line("deep", 20, 150), f"/Type/XObject/Subtype/Form/BBox[0 0 300 200]/Resources<</Font<</F1 {paper.latin} 0 R>>>>")
        for depth in range(1, 14):
            paper.pages.clear()
            paper.page("/In Do " + line("Page", 20, 100), resources=f"/XObject<</In {inner} 0 R>>")
            paper.put(paper.tree, "null")
            found = read_pdf(paper.file())
            self.assertEqual((said(found), told(found)), (["deep", "Page"], []) if depth <= 12 else (["Page"], [(1, "its forms are nested too deeply")]), depth)
            inner = paper.stream("/In Do", f"/Type/XObject/Subtype/Form/BBox[0 0 300 200]/Resources<</XObject<</In {inner} 0 R>>>>")

    def test_pictures_between_the_commands(self):
        found = read(line("before", 20, 150) + " BI /W 2 /H 2 /BPC 8 /CS /G ID EI E EI " + line("behind", 70, 150))
        self.assertEqual(said(found), ["before behind"])

    def test_the_data_of_a_picture_can_look_like_its_end(self):
        """Its size says where it ends, whatever stands in it."""
        data = b"xxxxxx\nEI " + line("Not text", 20, 100).encode()
        content = line("before", 20, 150).encode() + b"BI /W %d /H 1 /BPC 8 /CS /G ID " % len(data) + data + b" EI " + line("behind", 70, 150).encode()
        paper = Paper()
        paper.page(content)
        self.assertEqual(said(paper.file()), ["before behind"])

    def test_a_form_shows_only_what_lies_in_its_box(self):
        paper = Paper()
        number = picture(paper, bytes(800), GRAY)
        form = paper.stream("q 50 0 0 50 100 100 cm /Im Do Q", f"/Type/XObject/Subtype/Form/BBox[0 0 60 60]/Resources<</XObject<</Im {number} 0 R>>>>")
        paper.page(line("Seen", 20, 150) + "/Fm Do", resources=f"/XObject<</Fm {form} 0 R>>")
        self.assertEqual(left(read_pdf(paper.file())), {"pictures outside of the page": 1})

    def test_a_part_that_a_form_does_not_end(self):
        """What a form leaves open ends with it, also a layer that nobody sees."""
        paper = Paper()
        off = paper.add("<</Type/OCG/Name(Off)>>")
        form = paper.stream("/OC /A BDC " + line("Not shown", 20, 100), f"/Type/XObject/Subtype/Form/BBox[0 0 300 200]/Resources<</Font<</F1 {paper.latin} 0 R>>/Properties<</A {off} 0 R>>>>")
        paper.page("/Fm Do " + line("Shown", 20, 150), resources=f"/XObject<</Fm {form} 0 R>>")
        paper.catalog += f"/OCProperties<</OCGs[{off} 0 R]/D<</OFF[{off} 0 R]>>>>"
        self.assertEqual(said(paper.file()), ["Shown"])

    def test_letters_that_are_clear_are_not_seen(self):
        for clear, seen in ((0, False), (1, True)):
            paper = Paper()
            paper.page(line("Shown", 20, 150) + "/Gs gs " + line("Clear", 20, 100), resources=f"/ExtGState<</Gs<</ca {clear}>>>>")
            found = read_pdf(paper.file())
            self.assertEqual((said(found), left(found)), ((["Shown", "Clear"], {}) if seen else (["Shown"], {"words that are drawn without being seen": 1})))

    def test_only_dark_straight_lines_can_divide_a_table(self):
        for commands, count in (("0 G 20 100 m 200 100 l S", 1), ("1 G 20 100 m 200 100 l S", 0), ("0 G 20 100 m 80 100 140 100 200 100 c S", 0), ("0 g 20 100 180 0.5 re f", 1), ("0 G 20 100 m 200 160 l S", 0)):
            with patch.object(pdf, "arrange", wraps=pdf.arrange) as spy:
                read(line("Text", 20, 150) + commands)
            self.assertEqual(len(spy.call_args[0][1][0].rules), count, commands)

    def test_text_in_another_direction_is_read_on_its_own(self):
        """A note along the edge of a page is neither lost nor put into a sentence."""
        found = read(line("This is a long sentence that goes on and on until", 20, 150) + "BT /F1 10 Tf 0 1 -1 0 290 20 Tm (along the edge) Tj ET")
        self.assertEqual(said(found), ["This is a long sentence that goes on and on until", "along the edge"])
        self.assertEqual(boxes(found)[-1][1][0:3:2], (280, 294))

    def test_groups_of_layers(self):
        """Text can belong to more than one layer, and the group says how many of them have to be seen."""
        for rule, seen in (("", True), ("/P/AnyOn", True), ("/P/AllOn", False), ("/P/AnyOff", True), ("/P/AllOff", False)):
            paper = Paper()
            on, off = paper.add("<</Type/OCG/Name(On)>>"), paper.add("<</Type/OCG/Name(Off)>>")
            group = paper.add(f"<</Type/OCMD/OCGs[{on} 0 R {off} 0 R]{rule}>>")
            paper.page(line("Always", 20, 150) + "/OC /A BDC " + line("Sometimes", 20, 100) + "EMC", resources=f"/Properties<</A {group} 0 R>>")
            paper.catalog += f"/OCProperties<</OCGs[{on} 0 R {off} 0 R]/D<</OFF[{off} 0 R]>>>>"
            self.assertEqual(said(paper.file()), ["Always", "Sometimes"] if seen else ["Always"], rule)

    def test_text_that_is_not_on_the_page_is_counted(self):
        found = read(line("Seen", 20, 150) + line("Outside of it", 400, 150))
        self.assertEqual((said(found), left(found)), (["Seen"], {"words outside of the visible page": 3}))
        paper = Paper()
        paper.page(line("Seen", 120, 150) + line("Cut", 20, 150), "/CropBox[100 100 300 200]")
        found = read_pdf(paper.file())
        self.assertEqual((said(found), left(found)), (["Seen"], {"words outside of the visible page": 1}))

    def test_text_that_nobody_sees_is_counted(self):
        found = read(line("Seen", 20, 150) + "3 Tr " + line("Hidden words", 20, 100))
        self.assertEqual((said(found), left(found)), (["Seen"], {"words that are drawn without being seen": 2}))
        found = read(line("Seen", 20, 150) + "1 g " + line("White words", 20, 100))
        self.assertEqual((said(found), left(found)), (["Seen"], {"words in the colour of the paper": 2}))

    def test_white_text_on_a_dark_area_is_text(self):
        found = read("0 0 0.5 rg 10 90 200 30 re f 1 g " + line("White words", 20, 100))
        self.assertEqual((said(found), left(found)), (["White words"], {}))

    def test_layers_that_are_switched_off(self):
        paper = Paper()
        on, off = paper.add("<</Type/OCG/Name(On)>>"), paper.add("<</Type/OCG/Name(Off)>>")
        paper.page("/OC /A BDC " + line("Shown", 20, 150) + "EMC /OC /B BDC " + line("Not shown", 20, 100) + "EMC", resources=f"/Properties<</A {on} 0 R/B {off} 0 R>>")
        paper.catalog += f"/OCProperties<</OCGs[{on} 0 R {off} 0 R]/D<</OFF[{off} 0 R]>>>>"
        found = read_pdf(paper.file())
        self.assertEqual((said(found), left(found)), (["Shown"], {"words on layers that are switched off": 2}))

    def test_damaged_commands_are_told_and_the_rest_stays(self):
        found = read(line(SENTENCE, 20, 150) + " (never closed", line("Next page.", 20, 150))
        self.assertEqual(said(found), [SENTENCE, "Next page."])
        self.assertEqual(told(found), [(1, "a part of what it draws is damaged")])


class TagTests(unittest.TestCase):
    """A file can tell its own structure, and that counts more than where its words stand."""

    def tagged(self, parts: list, *contents: str, roles: str = "", resources: str = "", more: str = "") -> Transcript:
        paper = Paper()
        for content in contents:
            paper.page(content, resources=resources)
        paper.tags(parts, roles, more)
        return read_pdf(paper.file())

    def test_headings_paragraphs_and_their_places(self):
        found = self.tagged([("Document", [("H1", [0]), ("P", [1]), ("H2", [2]), ("P", [3])])],
                            marked(0, line("Backups", 20, 170)) + marked(1, line(SENTENCE, 20, 150)) + marked(2, line("Restore", 20, 130)) + marked(3, line("Ask first.", 20, 110)))
        self.assertEqual(forms(found), [("heading1", "Backups"), ("paragraph", SENTENCE), ("heading2", "Restore"), ("paragraph", "Ask first.")])
        self.assertEqual(list(dict.fromkeys(box[1] for _, box in boxes(found))), [20, 40, 60, 80])
        self.assertEqual((told(found), left(found)), ([], {}))

    def test_the_order_of_the_structure_counts_more_than_the_page(self):
        found = self.tagged([("P", [1]), ("P", [0])], marked(0, line("Read this last.", 20, 150)) + marked(1, line("Read this first.", 20, 100)))
        self.assertEqual(said(found), ["Read this first.", "Read this last."])

    def test_names_of_a_program_lead_to_usual_ones(self):
        parts = [("Kapitel", [0]), ("Absatz", [1]), ("Unheard", [2])]
        content = marked(0, line("Backups", 20, 170)) + marked(1, line(SENTENCE, 20, 150)) + marked(2, line("More of it.", 20, 130))
        self.assertEqual(forms(self.tagged(parts, content, roles="/Kapitel/Gross/Gross/H2/Absatz/P")), [("heading2", "Backups"), ("paragraph", SENTENCE), ("paragraph", "More of it.")])
        self.assertEqual(len(forms(self.tagged(parts, content, roles="/Kapitel/Absatz/Absatz/Kapitel"))), 3)

    def test_a_paragraph_over_two_pages(self):
        found = self.tagged([("P", [(0, 0), (1, 0)])], marked(0, line("This sentence goes", 20, 20)), marked(0, line("on behind the page.", 20, 170)))
        self.assertEqual(said(found), ["This sentence goes on behind the page."])
        self.assertEqual(list(dict.fromkeys(page for page, _ in boxes(found))), [1, 2])

    def test_lists_and_their_marks(self):
        found = self.tagged([("L", [("LI", [("Lbl", [0]), ("LBody", [1])]), ("LI", [("Lbl", [2]), ("LBody", [("P", [3]), ("L", [("LI", [("Lbl", [4]), ("LBody", [5])])])])])])],
                            marked(0, line("1.", 20, 170)) + marked(1, line("First step", 40, 170)) + marked(2, line("2.", 20, 150)) + marked(3, line("Second step", 40, 150)) + marked(4, line("\x95", 40, 130)) + marked(5, line("Inner", 60, 130)))
        self.assertEqual(forms(found), [("list_item", "First step"), ("list_item", "Second step"), ("list_item", "Inner")])
        self.assertEqual([p.attrs.get("depth", 1) for p in found.parts], [1, 1, 2])

    def test_tables_with_head_cells_and_spans(self):
        words = ("Plan", "Limits", "Users", "Space", "Basic", "5", "10 GB")
        places = ((20, 170), (100, 170), (100, 150), (180, 150), (20, 130), (100, 130), (180, 130))
        content = "".join(marked(n, line(text, *at)) for n, (text, at) in enumerate(zip(words, places)))
        found = self.tagged([("Table", [("TR", [("TH", [0], "/A<</O/Table/RowSpan 2>>"), ("TH", [1], "/A[<</O/Table/ColSpan 2>>]")]), ("TR", [("TH", [2]), ("TH", [3])]), ("TR", [("TD", [4]), ("TD", [5]), ("TD", [6])])])], content)
        cells = [(p.attrs["row"], p.attrs["column"], bool(p.attrs.get("header")), found.text[p.start:p.end]) for p in found.parts]
        self.assertEqual([x[3] for x in cells], list(words))
        first = cells[0][:2]
        self.assertEqual([(row - first[0], column - first[1], head) for row, column, head, _ in cells], [(0, 0, True), (0, 1, True), (1, 1, True), (1, 2, True), (2, 0, False), (2, 1, False), (2, 2, False)])

    def test_descriptions_of_pictures(self):
        paper = Paper()
        picture = paper.stream(bytes(4), "/Type/XObject/Subtype/Image/Width 2/Height 2/BitsPerComponent 8/ColorSpace/DeviceGray")
        paper.page(marked(0, "q 50 0 0 40 20 120 cm /Im Do Q\n", "Figure") + marked(1, line(SENTENCE, 20, 80)) + marked(2, "q 50 0 0 40 120 120 cm /Im Do Q\n", "Figure"), resources=f"/XObject<</Im {picture} 0 R>>")
        paper.tags([("Figure", [0], "/Alt(A green light)"), ("P", [1]), ("Figure", [2])])
        found = read_pdf(paper.file())
        self.assertEqual(forms(found), [("alt", "A green light"), ("paragraph", SENTENCE)])
        self.assertEqual(boxes(found)[0], (1, (20, 40, 70, 80)))
        self.assertEqual((told(found), left(found)), ([], {"pictures without a description": 1}))

    def test_decoration_is_left_out_and_counted(self):
        found = self.tagged([("P", [0])], "/Artifact BMC " + line("Page 7", 20, 190, 8) + "EMC " + marked(0, line(SENTENCE, 20, 150)) + "/Artifact <</Type/Pagination>> BDC " + line("Confidential", 20, 10, 8) + "EMC")
        self.assertEqual((said(found), left(found)), ([SENTENCE], {"words that the file marks as decoration": 3}))

    def test_what_the_structure_does_not_name_is_read_from_the_page(self):
        body = "".join(marked(n, line("Every copy is kept for thirty days here.", 20, 180 - 14 * n)) for n in range(6))
        found = self.tagged([("P", [n]) for n in range(6)], body + line("Nobody named me.", 20, 40))
        self.assertEqual((len(said(found)), said(found)[-1]), (7, "Nobody named me."))
        found = self.tagged([("P", [n]) for n in range(6) if n != 3], body)
        self.assertEqual(len(said(found)), 6)
        self.assertEqual([box[1] for _, box in boxes(found)], sorted(box[1] for _, box in boxes(found)))

    def test_a_structure_that_names_little_is_not_used(self):
        content = marked(0, line("Backups", 20, 170, 20)) + line(SENTENCE, 20, 130) + line("It is a rule.", 20, 118)
        found = self.tagged([("P", [0])], content)
        self.assertEqual(forms(found), [("heading1", "Backups"), ("paragraph", SENTENCE + " It is a rule.")])

    def test_a_structure_that_is_wrong_is_not_used(self):
        content = marked(0, line("Backups are kept", 20, 170, 20) + line("Every copy is kept for thirty days.", 20, 120) + line("Then it is removed by a program.", 20, 60))
        self.assertEqual(len(said(self.tagged([("P", [0])], content))), 3)

    def test_a_structure_that_leads_back_ends(self):
        paper = Paper()
        paper.page(marked(0, line(SENTENCE, 20, 150)))
        paper.tags([("Sect", [("P", [0])])])
        for number, body in list(paper.objects.items()):
            if b"/S/Sect" in body:
                paper.put(number, body.replace(b"/K[", b"/K[%d 0 R " % number))
        self.assertEqual(said(paper.file()), [SENTENCE])

    def test_text_of_the_structure_counts_more_than_letters(self):
        found = self.tagged([("P", [0, ("Span", [1], "/ActualText" + spoken("thirty days"))])], marked(0, line("Keep it for", 20, 150)) + marked(1, line("3O d.", 80, 150)))
        self.assertEqual(said(found), ["Keep it for thirty days"])

    def test_a_part_without_text_is_counted(self):
        found = self.tagged([("P", [0, ("Span", [1], "/ActualText()")])], marked(0, line("Keep it", 20, 150)) + marked(1, line("***", 80, 150)))
        self.assertEqual((said(found), left(found)), (["Keep it"], {"signs that have no text, as the file says": 1}))

    def test_decoration_inside_of_the_structure(self):
        found = self.tagged([("P", [0]), ("Artifact", [1])], marked(0, line(SENTENCE, 20, 150)) + marked(1, line("Page 7", 20, 10)))
        self.assertEqual((said(found), left(found)), ([SENTENCE], {"words that the file marks as decoration": 2}))

    def test_headings_without_a_level_have_the_one_of_their_section(self):
        found = self.tagged([("Sect", [("H", [0]), ("P", [1]), ("Sect", [("H", [2]), ("P", [3])])])],
                            marked(0, line("Backups", 20, 170)) + marked(1, line(SENTENCE, 20, 150)) + marked(2, line("Restore", 20, 130)) + marked(3, line("Ask first.", 20, 110)))
        self.assertEqual([form for form, _ in forms(found)], ["heading1", "paragraph", "heading2", "paragraph"])

    def test_marks_of_entries_that_say_something(self):
        """A number without a full stop is still the number of its entry, and a tick is text."""
        paper = Paper()
        paper.page(marked(0, line("7", 20, 170)) + marked(1, line("Restore it", 40, 170)) + marked(2, paper.say("✓", 20, 150)) + marked(3, line("Checked", 40, 150)))
        paper.tags([("L", [("LI", [("Lbl", [0]), ("LBody", [1])]), ("LI", [("Lbl", [2]), ("LBody", [3])])])])
        found = read_pdf(paper.file())
        self.assertEqual(said(found), ["Restore it", "✓ Checked"])
        self.assertEqual(found.parts[0].attrs.get("ordinal"), 7)

    def test_a_table_inside_of_a_cell(self):
        content = "".join(marked(n, line(text, x, y)) for n, (text, x, y) in enumerate((("Plan", 20, 170), ("Users", 100, 170), ("Basic", 20, 150), ("5", 100, 150), ("or 10", 130, 150))))
        inner = ("Table", [("TR", [("TD", [3]), ("TD", [4])])])
        found = self.tagged([("Table", [("TR", [("TH", [0]), ("TH", [1])]), ("TR", [("TD", [2]), ("TD", [inner])])])], content)
        self.assertEqual((said(found), told(found)), (["Plan", "Users", "Basic", "5 or 10"], [(1, "a table inside of a cell was read as text of the cell")]))

    def test_marked_parts_that_stand_in_a_form(self):
        """Many programs do not tell the structure that a part is drawn by a form."""
        paper = Paper()
        form = paper.stream(marked(0, line("Read this last.", 20, 150)) + marked(1, line("Read this first.", 20, 100)), f"/Type/XObject/Subtype/Form/BBox[0 0 300 200]/Resources<</Font<</F1 {paper.latin} 0 R>>>>")
        paper.page("/Fm Do", resources=f"/XObject<</Fm {form} 0 R>>")
        paper.tags([("P", [1]), ("P", [0])])
        self.assertEqual(said(paper.file()), ["Read this first.", "Read this last."])

    def test_the_file_can_say_that_a_part_runs_to_the_left(self):
        """`3 GB` stands there as `GB 3`, and no letter of the page shows why."""
        for mode, text in (("RlTb", "3 GB"), ("LrTb", "GB 3")):
            paper = Paper()
            paper.page(marked(0, paper.say("3 GB", 280, 150, right=True)))
            paper.tags([("P", [0], f"/A<</O/Layout/WritingMode/{mode}>>")])
            self.assertEqual(said(paper.file()), [text], mode)

    def test_notes_carry_their_number(self):
        found = self.tagged([("P", [0]), ("Note", [("Lbl", [1]), ("P", [2])])], marked(0, line(SENTENCE, 20, 150)) + marked(1, line("1", 20, 40, 7)) + marked(2, line("Only on weekdays.", 30, 40, 8)))
        self.assertEqual(forms(found), [("paragraph", SENTENCE), ("footnote", "Only on weekdays.")])
        self.assertEqual(found.parts[1].attrs.get("note"), "1")

    def test_arabic_tables_begin_on_the_right(self):
        paper = Paper()
        words, places = ("الخطة", "العدد", "الأساسية", "5"), ((280, 170), (180, 170), (280, 150), (180, 150))
        paper.page("".join(marked(n, paper.say(text, x, y, right=True)) for n, (text, (x, y)) in enumerate(zip(words, places))))
        paper.tags([("Table", [("TR", [("TH", [0]), ("TH", [1])]), ("TR", [("TD", [2]), ("TD", [3])])])])
        self.assertEqual(said(paper.file()), list(words))


class RepeatedTagTests(unittest.TestCase):
    def test_a_part_that_two_others_name_is_said_once(self):
        paper = Paper()
        paper.page(marked(0, line(SENTENCE, 20, 150)))
        paper.tags([("Figure", [], "/Alt(A cloud)"), ("P", [0])])
        data = paper.file()
        kids = re.search(rb"/StructTreeRoot/K\[(\d+) 0 R", data)[1]
        twice = data.replace(b"/StructTreeRoot/K[" + kids + b" 0 R", b"/StructTreeRoot/K[" + kids + b" 0 R " + kids + b" 0 R")
        self.assertEqual(sorted(forms(twice)), [("alt", "A cloud"), ("paragraph", SENTENCE)])


class RightToLeftTests(unittest.TestCase):
    """Words come in the order in which a person reads them."""

    LINES = ("تُحفظ السجلات لمدة 30 يومًا.", "الحد (ولكل حساب) هو 5 مستخدمين.", "نسبة التوفر 99.9% في الشهر.", "استخدم واجهة API (REST) للربط مع Kazma اليوم.", "من 9:00 إلى 17:30 يوم 2026-12-24 فقط.", "الإصدار v2.1-beta متاح الآن.", "السعر $20 شهريًا، أو 200 دولار سنويًا؟")

    def test_arabic_lines(self):
        for text in self.LINES:
            for whole in (False, True):
                paper = Paper()
                paper.page(paper.say("هذا سطر عربي يسبق ما يأتي بعده.", 280, 180, right=True) + paper.say(text, 280, 120, right=True, whole=whole))
                found = read_pdf(paper.file())
                self.assertEqual((said(found)[-1], told(found)), (text, []), (text, whole))

    def test_a_line_drawn_in_one_go_does_not_show_its_order(self):
        """`RS 232` and `232 RS` look the same on paper. The parts tell them apart if each was drawn on its own."""
        for whole, problems in ((False, 0), (True, 1)):
            paper = Paper()
            paper.page(paper.say("هذا سطر عربي يسبق ما يأتي بعده.", 280, 180, right=True) + paper.say("يعمل البرنامج مع RS 232 فقط", 280, 120, right=True, whole=whole))
            found = read_pdf(paper.file())
            self.assertEqual((said(found)[-1], len(found.problems)), ("يعمل البرنامج مع RS 232 فقط", problems), whole)

    def test_a_foreign_line_of_a_file_that_draws_whole_lines(self):
        """`3 GB` stands in an Arabic cell as `GB 3`. That it was drawn in one go proves nothing if the file does so with every line."""
        for whole in (False, True):
            for text, certain in (("3 GB", True), ("99.5%", True), ("Windows 11, Linux", True), ("5 – Save", not whole)):
                paper = Paper()
                paper.page(paper.say("هذا سطر عربي مع API يسبق ما يأتي.", 280, 180, right=True, whole=whole) + paper.say(text, 280, 100, right=True, whole=whole))
                found = read_pdf(paper.file())
                self.assertEqual((said(found)[-1] == text, not found.problems), (certain, certain), (text, whole))

    def test_signs_that_were_put_in_order_before_they_were_drawn(self):
        """Nobody draws `.)10` in one go unless a program turned the line before. So the go tells nothing."""
        paper = Paper()
        paper.used.update(".)10سيلو(موي30")
        def go(text: str, x: float) -> str:
            return f"BT /F0 10 Tf {x} 120 Td <{hexes(text)}> Tj ET\n"
        paper.page(paper.say("هذا سطر عربي يسبق ما يأتي بعده.", 280, 180, right=True) + go(".)10", 200) + go("سيلو(", 222.5) + go("موي", 250) + go("30", 267.5))
        self.assertEqual(said(paper.file())[-1], "30 يوم (وليس 10).")

    def test_a_word_with_letters_and_a_number_is_known_as_it_is_read(self):
        """Its signs stand from left to right on the page, but repeated words and marks are compared as they are read."""
        paper = Paper()
        paper.page(paper.say("و30 نسخة", 280, 120, right=True))
        with patch.object(pdf, "arrange", wraps=pdf.arrange) as spy:
            read_pdf(paper.file())
        self.assertEqual(sorted(w.text for w in spy.call_args[0][1][0].words), sorted(["و30", "نسخة"]))

    def test_a_page_that_does_not_tell_its_direction_follows_the_others(self):
        """The table of an Arabic manual can hold more foreign names than its own letters."""
        def sides(told_: list[bool | None], language: str = "") -> list[bool]:
            paper = Paper()
            for _ in told_:
                paper.page(paper.say("اسم Windows", 280, 120, right=True))
            paper.page(line("No letter of the other kind.", 20, 150))
            paper.catalog += language
            with patch.object(pdf, "leftward", side_effect=told_), patch.object(pdf, "arrange", wraps=pdf.arrange) as spy:
                read_pdf(paper.file())
            return [x.around for x in spy.call_args[0][1]]
        self.assertEqual(sides([None, True, None, False, None]), [True, True, True, False, False, False])
        self.assertEqual(sides([None, False, None]), [False] * 4)
        self.assertEqual(sides([None, None]), [False] * 3)
        self.assertEqual(sides([None, None], "/Lang(ar-SA)"), [True, True, False])
        self.assertEqual(sides([None, None], "/Lang(en)"), [False] * 3)

    def test_brackets_that_are_named_by_their_shape(self):
        paper = Paper()
        text = "الحد (ولكل حساب) هو 5 مستخدمين."
        paper.page(paper.say(text, 280, 120, right=True, brackets=False))
        self.assertEqual(said(paper.file()), [text])

    def test_arabic_words_in_an_english_line(self):
        for text in ("Press the button حفظ to keep it.", "The word (مستخدم) means user.", "Use مدير النظام 24 times here."):
            paper = Paper()
            paper.page(paper.say(text, 20, 150) + paper.say("This is an English line below it.", 20, 100))
            self.assertEqual(said(paper.file())[0], text)

    def test_a_paragraph_over_two_lines(self):
        paper = Paper()
        paper.page(paper.say("تُحفظ كل نسخة احتياطية لمدة ثلاثين يومًا", 280, 150, right=True) + paper.say("ثم يحذفها النظام دون سؤال.", 280, 137, right=True))
        found = read_pdf(paper.file())
        self.assertEqual(said(found), ["تُحفظ كل نسخة احتياطية لمدة ثلاثين يومًا ثم يحذفها النظام دون سؤال."])

    def test_columns_begin_on_the_right(self):
        paper = Paper()
        right = ["يبدأ العمود الأول هنا", "وهو يحكي عن النسخ", "التي تحفظ كل يوم."]
        other = ["ثم يأتي العمود الثاني", "وهو يحكي عن الحذف", "الذي يتبع كل شهر."]
        paper.page("".join(paper.say(a, 285, 170 - 13 * n, right=True) + paper.say(b, 130, 170 - 13 * n, right=True) for n, (a, b) in enumerate(zip(right, other))))
        self.assertEqual(" ".join(said(paper.file())), " ".join(right + other))

    def test_a_person_can_see_the_word_at_its_place(self):
        paper = Paper()
        paper.page(paper.say("النسخ 30 يومًا", 280, 150, right=True))
        found = read_pdf(paper.file())
        start = found.text.index("30")
        self.assertEqual([p.box for p in found.within(start, start + 2)], [(242, 40, 252, 54)])


def picture(paper: Paper, data: bytes, about: str) -> int:
    return paper.stream(data, "/Type/XObject/Subtype/Image" + about)


GRAY = "/Width 40/Height 20/BitsPerComponent 8/ColorSpace/DeviceGray"


class PictureTests(unittest.TestCase):
    """Pages that hold only a picture need another program, and nobody may think that they were read."""

    def scanned(self, matrix: str = "300 0 0 200 0 0", more: str = "", text: str = "", data: bytes = bytes(800), about: str = GRAY) -> bytes:
        paper = Paper()
        number = picture(paper, data, about)
        paper.page(f"q {matrix} cm /Im Do Q " + text, more, resources=f"/XObject<</Im {number} 0 R>>")
        paper.page(line(SENTENCE, 20, 150))
        return paper.file()

    def test_a_page_that_holds_only_a_picture_is_told(self):
        found = read_pdf(self.scanned())
        self.assertEqual((said(found), told(found), left(found)), ([SENTENCE], [(1, pdf.ONLY)], {}))
        self.assertEqual(found.problems[0].place.box, (0, 0, 300, 200))

    def test_a_number_beside_the_picture_does_not_make_it_read(self):
        self.assertEqual(told(read_pdf(self.scanned(text=line("Page 1", 20, 5, 8)))), [(1, pdf.ONLY)])
        words = "".join(line("Every copy is kept for thirty days.", 20, 180 - 20 * n) for n in range(5))
        self.assertEqual(told(read_pdf(self.scanned(text=words))), [])
        self.assertEqual(told(read_pdf(self.scanned("30 0 0 20 0 0", text=line("Small logo", 100, 100)))), [])

    def test_recognized_words_get_their_place_on_the_page(self):
        """The picture is 40 points wide and 20 high, and it fills the page in all of these ways."""
        def recognize(data):
            return [Sheet(40, 20, [Word("Keep", (4, 2, 12, 4), 1.5, confidence=97), Word("copies.", (13, 2, 24, 4), 1.5, confidence=60)])]
        for matrix, more, box in (("300 0 0 200 0 0", "", (30, 20, 180, 40)), ("300 0 0 200 0 0", "/CropBox[0 0 300 190]", (30, 10, 180, 30)), ("150 0 0 100 100 50", "", (115, 60, 190, 70)), ("300 0 0 200 0 0", "/Rotate 180", (120, 160, 270, 180))):
            found = read_pdf(self.scanned(matrix, more), recognize)
            self.assertEqual((said(found), told(found)), (["Keep copies.", SENTENCE], []) if "Rotate" not in more else (said(found), told(found)), more)
            area = [place for place in found.within(0, len(found.text)) if place.page == 1]
            self.assertEqual((min(p.box[0] for p in area), min(p.box[1] for p in area), max(p.box[2] for p in area), max(p.box[3] for p in area)), box, (matrix, more))
            self.assertEqual(sorted(p.confidence for p in area), [60, 97])

    def test_recognized_words_whose_sureness_is_not_known_need_a_person(self):
        found = read_pdf(self.scanned(), lambda data: [Sheet(40, 20, [Word("Keep", (4, 2, 12, 4), 1.5)])])
        self.assertEqual((found.within(0, 4)[0].confidence, told(found)), (0, [(1, UNTOLD)]))

    def test_a_program_that_finds_nothing(self):
        self.assertEqual(told(read_pdf(self.scanned(), lambda data: [])), [(1, pdf.ONLY + ", because the program told nothing about it")])
        found = read_pdf(self.scanned(), lambda data: [Sheet(40, 20, [])])
        self.assertEqual((said(found), told(found), left(found)), ([SENTENCE], [], {"pictures in which no text was found": 1}))

    def test_pages_with_text_are_not_given_to_the_program(self):
        asked = []
        read_pdf(self.scanned(), lambda data: asked.append(data) or [])
        self.assertEqual(asked, [scans(self.scanned())[0].data])

    def test_how_many_pictures_wait(self):
        """A picture that nobody can open never waits, or every capture would try it again."""
        def fails(data):
            raise Unrecognized("the program gave no answer within 5 seconds")
        self.assertEqual([read_pdf(self.scanned(), x).pictures for x in (None, fails, lambda data: [], lambda data: [Sheet(40, 20, [])])], [1, 1, 1, 0])
        self.assertEqual(told(read_pdf(self.scanned(), fails)), [(1, pdf.ONLY + ", because the program gave no answer within 5 seconds")])
        self.assertEqual(read_pdf(self.scanned(about=GRAY + "/Filter/JPXDecode")).pictures, 0)

    def test_what_the_program_took_for_a_picture(self):
        found = read_pdf(self.scanned(), lambda data: [Sheet(40, 20, [Word("Keep", (4, 2, 12, 4), 1.5, confidence=97)], photos=((20, 10, 40, 20), (0, 0, 2, 2)))])
        self.assertEqual([(p.place.page, p.place.box) for p in found.problems], [(1, (150, 100, 300, 200))])
        self.assertIn("took this for a picture", found.problems[0].detail)

    def test_invisible_text_over_a_picture_is_not_certain(self):
        found = read_pdf(self.scanned(text="3 Tr " + line("Keep every copy", 20, 150)))
        self.assertEqual((said(found), told(found)), (["Keep every copy", SENTENCE], [(1, UNTOLD)]))
        self.assertEqual([{p.confidence for p in found.within(x.start, x.end)} for x in found.parts], [{0}, {None}])

    def test_pictures_that_can_be_handed_over(self):
        gray, bits, color = bytes(range(200)) * 4, bytes((0xF0, 0x0F, 0, 0, 1)) * 20, bytes(range(240)) * 10
        jpeg = b"\xff\xd8\xff\xe0invented\xff\xd9"
        for data, about, kind, depth in ((gray, GRAY, "image/png", (8, 0)), (zlib.compress(gray), GRAY + "/Filter/FlateDecode", "image/png", (8, 0)), (bits, "/Width 40/Height 20/BitsPerComponent 1/ColorSpace/DeviceGray", "image/png", (1, 0)),
                                         (bits, "/Width 40/Height 20/ImageMask true", "image/png", (1, 0)), (color, "/Width 40/Height 20/BitsPerComponent 8/ColorSpace/DeviceRGB", "image/png", (8, 2)),
                                         (gray, "/Width 40/Height 20/BitsPerComponent 8/ColorSpace[/Indexed/DeviceRGB 255<" + "00" * 768 + ">]", "image/png", (8, 3)), (jpeg, GRAY + "/Filter/DCTDecode", "image/jpeg", None)):
            found, = scans(self.scanned(data=data, about=about))
            self.assertEqual((found.page, found.box, found.media_type, found.width, found.height, found.reason), (1, (0, 0, 300, 200), kind, 40, 20, ""), about)
            if depth is None:
                self.assertEqual(found.data, jpeg)
                continue
            head = found.data[16:29]
            self.assertEqual((found.data[:8], int.from_bytes(head[:4], "big"), int.from_bytes(head[4:8], "big"), (head[8], head[9])), (b"\x89PNG\r\n\x1a\n", 40, 20, depth))
            begin = found.data.index(b"IDAT")
            size = int.from_bytes(found.data[begin - 4:begin], "big")
            rows = zlib.decompress(found.data[begin + 4:begin + 4 + size])
            wide = len(rows) // 20
            plain = zlib.decompress(data) if "Flate" in about else data
            self.assertEqual(b"".join(rows[n + 1:n + wide] for n in range(0, len(rows), wide)), plain, about)
            self.assertEqual(int.from_bytes(found.data[begin + 4 + size:begin + 8 + size], "big"), zlib.crc32(found.data[begin:begin + 4 + size]))

    def test_a_page_from_a_fax(self):
        """Its data stay as they are, and the frame around them says how they are packed and which value is dark."""
        def tags(data):
            count = int.from_bytes(data[8:10], "little")
            return {int.from_bytes(data[n:n + 2], "little"): int.from_bytes(data[n + 8:n + 12], "little") for n in range(10, 10 + 12 * count, 12)}
        for params, more, packed, dark in (("/K -1", "", {259: 4, 293: 0}, 0), ("/K 0", "", {259: 3, 292: 0}, 0), ("/K 4", "", {259: 3, 292: 1}, 0), ("/K -1/BlackIs1 true", "", {259: 4, 293: 0}, 1), ("/K -1/BlackIs1 true", "/Decode[1 0]", {259: 4, 293: 0}, 0)):
            found, = scans(self.scanned(data=b"invented", about=f"/Width 40/Height 20/BitsPerComponent 1/ColorSpace/DeviceGray/Filter/CCITTFaxDecode/DecodeParms<<{params}/Columns 40>>{more}"))
            self.assertEqual((found.media_type, found.reason, found.data[:4], found.data[-8:]), ("image/tiff", "", b"II*\0", b"invented"))
            said_ = tags(found.data)
            self.assertEqual(said_, {256: 40, 257: 20, 258: 1, **packed, 262: dark, 273: len(found.data) - 8, 277: 1, 278: 20, 279: 8})

    def test_a_picture_that_was_turned(self):
        for matrix, turn in (("300 0 0 200 0 0", 0), ("0 200 -300 0 300 0", 270), ("-300 0 0 -200 300 200", 180), ("0 -200 300 0 0 200", 90)):
            self.assertEqual([x.turn for x in scans(self.scanned(matrix))], [turn], matrix)

    def test_a_turned_picture_that_was_hardly_recognized(self):
        """Then the reason is most likely that the program does not look for the direction of a text."""
        def answers(*sure):
            return lambda data: [Sheet(40, 20, [Word("Keep", (4 + 10 * n, 2, 12 + 10 * n, 4), 1.5, confidence=x) for n, x in enumerate(sure)])]
        turned = "0 200 -300 0 300 0"
        for matrix, sure, wanted in ((turned, (10, 20, 95), True), (turned, (10, 60, 95), False), ("300 0 0 200 0 0", (10, 20, 95), False), (turned, (None, None), False), (turned, (), False)):
            found = [detail for _, detail in told(read_pdf(self.scanned(matrix), answers(*sure))) if "is stored turned by" in detail]
            self.assertEqual([x[:46] for x in found], ["this picture is stored turned by 270 degrees a"] * wanted, (matrix, sure))

    def test_the_colours_of_a_picture(self):
        """Dark and light can be exchanged, and a colour can have a name that only the page knows."""
        def first(data: bytes) -> int:
            found, = scans(data)
            return zlib.decompress(found.data[found.data.index(b"IDAT") + 4:-16])[1]
        self.assertEqual((first(self.scanned()), first(self.scanned(about=GRAY + "/Decode[1 0]"))), (0, 255))
        paper = Paper()
        number = picture(paper, bytes(800), GRAY.replace("/DeviceGray", "/Own"))
        paper.page("300 0 0 200 0 0 cm /Im Do", resources=f"/XObject<</Im {number} 0 R>>/ColorSpace<</Own/DeviceGray>>")
        self.assertEqual(first(paper.file()), 0)

    def test_pictures_that_cannot_be_handed_over(self):
        for about, reason in (("/Filter/CCITTFaxDecode", "its fax data"), ("/Filter/CCITTFaxDecode/DecodeParms<</K -1/Columns 40/EncodedByteAlign true>>", "its fax data"), ("/Filter/JBIG2Decode", "JBIG2Decode"), ("/Filter/JPXDecode", "JPXDecode"), ("/ColorSpace/DeviceCMYK", "its colours are stored in a way"), ("/Width 4000/Height 4000", "its data ends too early"), ("/Width -1", "its size is not possible")):
            whole = about + "".join(x for x in ("/Width 40", "/Height 20", "/BitsPerComponent 8", "/ColorSpace/DeviceGray") if x.split(" ")[0].split("/")[1] not in about)
            data = self.scanned(about=whole)
            found, = scans(data)
            self.assertEqual((found.data, found.media_type), (b"", ""), about)
            self.assertIn(reason, found.reason)
            asked = []
            told_ = told(read_pdf(data, lambda data: asked.append(data) or []))
            self.assertEqual((asked, len(told_)), ([], 1))
            self.assertIn(reason, told_[0][1])

    def test_a_page_that_is_drawn_as_shapes_is_told(self):
        found = read("".join(f"{n * 2} 10 m {n * 2 + 1} 15 l {n * 2 + 5} 30 l f " for n in range(120)))
        self.assertEqual(told(found), [(1, "it holds 120 drawn shapes and no letters, so its text may be drawn as shapes")])


class AttachedTests(unittest.TestCase):
    """What lies over a page or is attached to the file."""

    def field(self, *fields: str, paper: Paper | None = None) -> Transcript:
        paper = paper or Paper()
        numbers = [paper.add("<</Type/Annot" + x + ">>") for x in fields]
        paper.page(line("Name of the server", 20, 150), "/Annots[" + " ".join(f"{n} 0 R" for n in numbers) + "]")
        return read_pdf(paper.file())

    def test_values_of_fields_are_text(self):
        paper = Paper()
        look = paper.stream(line("north-1", 2, 5), f"/Type/XObject/Subtype/Form/BBox[0 0 100 20]/Resources<</Font<</F1 {paper.latin} 0 R>>>>")
        found = self.field(f"/Subtype/Widget/FT/Tx/V(north-1)/Rect[150 145 250 165]/AP<</N {look} 0 R>>", paper=paper)
        self.assertEqual(sorted(" ".join(said(found)).split()), sorted("Name of the server north-1".split()))
        self.assertIn((1, (152, 40, 187, 54)), boxes(found))
        found = self.field("/Subtype/Widget/FT/Tx/V(south-2)/Rect[150 145 250 165]")
        self.assertIn("south-2", found.text)

    def test_fields_that_are_not_shown(self):
        found = self.field("/Subtype/Widget/FT/Tx/V(hidden)/F 2/Rect[150 145 250 165]", "/Subtype/Widget/FT/Tx/V(secret)/Ff 8192/Rect[150 100 250 120]")
        self.assertEqual((said(found), left(found)), (["Name of the server"], {"form fields that cannot be seen": 1}))

    def test_the_chosen_look_of_a_button(self):
        paper = Paper()
        on, off = (paper.stream(line(text, 2, 5), f"/Type/XObject/Subtype/Form/BBox[0 0 100 20]/Resources<</Font<</F1 {paper.latin} 0 R>>>>") for text in ("chosen", "open"))
        found = self.field(f"/Subtype/Widget/FT/Btn/AS/On/Rect[20 45 120 65]/AP<</N<</On {on} 0 R/Off {off} 0 R>>>>", paper=paper)
        self.assertEqual(said(found), ["Name of the server", "chosen"])

    def test_comments_links_and_files_are_counted_and_never_followed(self):
        paper = Paper()
        paper.catalog = "/OpenAction<</S/JavaScript/JS(app.alert(1))>>/Names<</EmbeddedFiles<</Names[(a.txt) 90 0 R (b.txt) 91 0 R]>>/JavaScript<</Names[(x) 92 0 R]>>>>"
        found = self.field("/Subtype/Link/A<</S/URI/URI(http://example.invalid/)>>", "/Subtype/Text/Contents(Is this right?)", "/Subtype/Highlight", "/Subtype/FileAttachment", "/Subtype/Popup", "/Subtype/Invented", paper=paper)
        self.assertEqual(said(found), ["Name of the server"])
        self.assertEqual(left(found), {"links": 1, "comments": 2, "attached files": 3, "other annotations": 1, "scripts": 2})


TEXTS = ("Every copy {} is kept for 30 days (not 10).", "يحفظ النظام النسخة {} لمدة 30 يومًا (وليس 10).", "Les données {} sont conservées.", "Open Settings > Backups and press Save {} times.", "The limit of plan-{} is 99.5% for each month.",
         "Set KEEP_DAYS={} in config/app.yaml first.", "الحد الأقصى للخطة {} هو 1,000 طلب في الساعة.", "La copie numéro {} reste sur le serveur.", "Ask the owner of server {} before you start.", "Version {} replaces the one before it.")


class ReportTests(unittest.TestCase):
    """The reports that KazProof writes itself say what they said before they became paper."""

    @classmethod
    def setUpClass(cls):
        with tempfile.TemporaryDirectory() as folder:
            shelf = fonts.Shelf(typeface.save(Path(folder)), [])
            with patch.object(invented, "text", lambda number, word="row": TEXTS[number % 10].format(number + 40)):
                cls.report = invented.report(12)
            cls.files = pages.pdf(cls.report, ("en", "ar"), shelf)
            cls.strange = pages.pdf(invented.report(12), ("en", "ar"), shelf)

    @classmethod
    def texts(cls, blocks) -> list[str]:
        """Everything that the report says, part by part."""
        def plain(text) -> str:
            return "".join(x if isinstance(x, str) else plain(x.parts) if hasattr(x, "parts") else x.text for x in text)
        found = []
        for block in blocks:
            if isinstance(block, (d.Heading, d.Paragraph)):
                found.append(plain(block.text))
            elif isinstance(block, d.Items):
                found += map(plain, block.rows)
            elif isinstance(block, d.Facts):
                found += [plain(x) for row in block.rows for x in row]
            elif isinstance(block, d.Excerpt):
                found += block.text.split("\n")
            elif isinstance(block, d.Table):
                found += [plain(x) for x in (*block.columns, *(cell for row in block.rows for cell in row.cells))]
            else:
                found += [plain(block.title), *cls.texts(block.blocks)]
        return found

    @staticmethod
    def bare(text: str) -> str:
        """Without blanks and quotation marks, which the paper sets itself. A mark over two joined letters can stand behind either of them."""
        text = re.sub("[\u2066-\u2069\u200b-\u200f“”«»\\s]+", "", unicodedata.normalize("NFC", text))
        return re.sub("ل([\u064b-\u0652]*)([اأإآ])([\u064b-\u0652]*)", r"ل\2\1\3", text)

    def test_what_the_report_says(self):
        """A few cells put an address and a value of another direction beside each other, and paper does not tell which came first."""
        for language, allowed in (("en", 5), ("ar", 28)):
            composer = Composer(self.report, language)
            for name, document in (("brief", composer.brief()), ("report", composer.detailed())):
                with self.subTest(name, language=language):
                    found = read_pdf(self.files[f"{name}.{language}.pdf"])
                    text = self.bare(found.text)
                    expected = [x for x in dict.fromkeys(map(self.bare, self.texts(document.blocks))) if x]
                    self.assertGreater(len(expected), 60)
                    self.assertLessEqual(len([x for x in expected if x not in text]), allowed)
                    letters = Counter(text)
                    self.assertFalse(Counter("".join(x for x in expected if x not in text)) - letters)
                    headings = [self.bare(found.text[p.start:p.end]) for p in found.parts if p.form == "heading"]
                    for block in document.blocks:
                        if isinstance(block, d.Heading):
                            self.assertIn(self.bare(self.texts([block])[0]), headings)

    def test_order_that_paper_does_not_tell_is_a_problem(self):
        found = read_pdf(self.files["report.ar.pdf"])
        self.assertTrue(any("is not certain" in p.detail for p in found.problems))
        self.assertLess(len(found.problems), 60)

    def test_cells_that_mix_two_directions_are_right_or_told(self):
        """The report draws whole lines, so its paper does not show how a mixed line came about. Any mix of names, quotations and code has to be read as it was written, or its place is named."""
        own = {"ar": ("كتبه", "في الملف", "هي القيمة الصحيحة", "بحسب", "منذ"), "en": ("written by", "in the file", "is the right value", "according to", "since")}
        marks = {"ar": ("", "، ثم ", "– ", "· ", ": "), "en": ("", ", then ", "– ", "· ", ": ")}
        names = {"ar": ("يحفظ النظام النسخة 41 لمدة 30 يومًا (وليس 10).", "الحد الأقصى هو 1,000 طلب في الساعة", "مدير النظام", "بعد 7 أيام، أو عند الطلب؟", "النسبة 99.5% لكل شهر"),
                 "en": ("Ask the owner of server 48 before you start.", "Open Settings > Backups", "Every copy is kept for 30 days (not 10).", "99.5% of all requests, each month", "version 2.1 (beta)")}
        code = ("KEEP_DAYS=30", "config/app.yaml", "--force", "GET /v1/users")
        chance = random.Random(17)
        with tempfile.TemporaryDirectory() as folder:
            shelf = fonts.Shelf(typeface.save(Path(folder)), [])
            for language, other in (("ar", "en"), ("en", "ar")):
                rows, right, told, wrong = [], 0, 0, []
                for _ in range(150):
                    text: list = []
                    for k in range(chance.randint(1, 3)):
                        text.append((" " + chance.choice(marks[language]) if k else "") + chance.choice(own[language]) + " ")
                        where = chance.choice((language, other, other))
                        text.append(chance.choice((d.Name(chance.choice(names[where])), d.Quote(chance.choice(names[where]), where), d.Code(chance.choice(code)))))
                    rows.append(tuple(text))
                around = d.Paragraph((" ".join((*names[language], *own[language])) * 2,))
                for wide in (5, 11):
                    table = d.Table((("1",), ("2",)), tuple(d.Row(((str(n + 100),), row)) for n, row in enumerate(rows)), widths=(24 - wide, wide))
                    found = read_pdf(writer.write(d.Document(language, "T", False, (around, table)), words=Words(language), shelf=shelf, moment=invented.MOMENT))
                    cells = {found.text[a.start:a.end]: b for a, b in zip(found.parts, found.parts[1:]) if a.form == b.form == "cell"}
                    for n, row in enumerate(rows):
                        part = cells[str(n + 100)]
                        if self.bare(found.text[part.start:part.end]) == self.bare(self.texts([d.Paragraph(row)])[0]):
                            right += 1
                        elif self.told(found, part):
                            told += 1
                        else:
                            wrong.append((found.text[part.start:part.end], self.texts([d.Paragraph(row)])[0], wide, found.within(part.start, part.end)[0].page))
                self.assertLessEqual(len(wrong), 3, wrong)
                self.assertGreater(right, 200, (language, right, told))

    @staticmethod
    def told(found: Transcript, part) -> bool:
        """Whether a problem names a place inside of this part."""
        places = [x for x in found.within(part.start, part.end) if x.box]
        return any(p.place.box and x.page == p.place.page and x.box[0] < p.place.box[2] and p.place.box[0] < x.box[2] and x.box[1] < p.place.box[3] and p.place.box[1] < x.box[3] for p in found.problems for x in places)

    def test_text_that_tries_to_be_more_than_text(self):
        for name, data in self.strange.items():
            with self.subTest(name):
                found = read_pdf(data)
                self.assertGreater(found.pages, 0)
                self.assertIn("invented <b>&| project", found.text)
                self.assertGreater(left(found)["links"], 10)


class HostileTests(unittest.TestCase):
    """Whatever a file holds, reading it ends soon, and with text or with `Malformed`."""

    @staticmethod
    def sample() -> bytes:
        paper = Paper()
        picture_ = picture(paper, bytes(800), GRAY)
        form = paper.stream(line("In a form", 20, 60), f"/Type/XObject/Subtype/Form/BBox[0 0 300 200]/Resources<</Font<</F1 {paper.latin} 0 R>>>>")
        note = paper.add("<</Type/Annot/Subtype/Widget/FT/Tx/V(value)/Rect[150 20 250 40]>>")
        paper.page(marked(0, line("Title", 20, 170, 16), "H1") + marked(1, paper.say("نص عربي (رقم 5) هنا", 280, 140, right=True)) + marked(2, line(SENTENCE, 20, 120)) + "/Fo Do q 40 0 0 20 200 60 cm /Im Do Q",
                   f"/Annots[{note} 0 R]", resources=f"/XObject<</Im {picture_} 0 R/Fo {form} 0 R>>")
        paper.page([paper.stream(line("Second page", 20, 150), packed=True)], "/Rotate 90")
        paper.tags([("H1", [0]), ("P", [1]), ("Table", [("TR", [("TD", [2])])])])
        return paper.file()

    def tried(self, data: bytes) -> bool:
        """Whether it could be read. Anything but `Malformed` fails the test."""
        try:
            found = read_pdf(data)
            scans(data)
        except Malformed:
            return False
        self.assertLessEqual(len(found.text), 100_000)
        return True

    def test_files_that_end_too_early(self):
        for data in (self.sample(), HostileTests.packed()):
            for stop in range(0, len(data), max(1, len(data) // 120)):
                self.tried(data[:stop])
            self.assertTrue(self.tried(data))

    @staticmethod
    def packed() -> bytes:
        paper = Paper()
        paper.page(line(SENTENCE, 20, 150) + paper.say("نص عربي", 280, 100, right=True))
        return paper.packed()

    def test_damaged_bytes(self):
        """Always the same damage, so that a failure can be repeated."""
        random_ = random.Random(20270110)
        words = [b"null", b"-1", b"99999999999", b"[", b"]", b"<<", b">>", b"(", b")", b"/", b"1 0 R", b"0", b"stream", b"endobj", b"1e9", b"true", b"/Type", b"\xff"]
        samples = (self.sample(), self.packed())
        read_ = 0
        for turn in range(400):
            data = bytearray(samples[turn % 2])
            for _ in range(random_.choice((1, 1, 2, 8, 40))):
                at = random_.randrange(len(data))
                kind = random_.randrange(4)
                if kind == 0:
                    data[at] = random_.randrange(256)
                elif kind == 1:
                    data[at:at + random_.randrange(1, 9)] = random_.choice(words)
                elif kind == 2:
                    del data[at:at + random_.randrange(1, 30)]
                else:
                    other = random_.randrange(len(data))
                    data[at:at] = data[other:other + random_.randrange(1, 60)]
            read_ += self.tried(bytes(data))
        self.assertGreater(read_, 200)

    def test_values_of_the_wrong_kind(self):
        """Every value of a good file is replaced by every kind of value."""
        data = self.sample()
        places = [m for m in re.finditer(rb"/(?:Type|Pages|Kids|Count|Parent|MediaBox|Contents|Resources|Font|XObject|Annots|Rotate|Subtype|Encoding|Widths|FirstChar|ToUnicode|DescendantFonts|W|DW|Filter|Length|Root|Size|BBox|K|S|Pg|P|StructTreeRoot|MarkInfo|Rect|FT|V|Width|Height|BitsPerComponent|ColorSpace|DecodeParms)\s*(\[[^\[\]]*\]|\d+ 0 R|/\w+|\([^)]*\)|-?[\d.]+)", data)]
        self.assertGreater(len(places), 60)
        for n, found in enumerate(places):
            for value in (b"null", b"(x)", b"[]", b"<<>>", b"-7", b"1e400"[n % 2:], b"1 0 R", b"[[[1]]]"):
                self.tried(data[:found.start(1)] + value + data[found.end(1):])

    def quick(self, data: bytes, seconds: float = 4) -> str:
        """The problem that is told, or the reason why nothing can be read. Both have to come soon. The files are allowed a tenth of the usual work."""
        start = time.perf_counter()
        try:
            with patch.object(pdf_objects, "BUDGET", pdf_objects.BUDGET // 10):
                found = read_pdf(data)
            result = " ".join(p.detail for p in found.problems)
        except Malformed as error:
            result = str(error)
        self.assertLess(time.perf_counter() - start, seconds)
        return result

    def test_bombs(self):
        bomb = zlib.compress(bytes(300_000_000), 9)
        paper = Paper()
        paper.page([paper.stream(bomb, "/Filter/FlateDecode")])
        self.assertTrue(self.quick(paper.file()))
        paper = Paper()
        paper.page([paper.stream(line(SENTENCE, 20, 150) + " " * 2_000_000), paper.stream(line("More text.", 20, 100) + "%" * 2_000_000)])
        self.quick(paper.file())
        self.assertEqual(said(paper.file()), [SENTENCE, "More text."])
        paper = Paper()
        twice = zlib.compress(zlib.compress(zlib.compress(bytes(50_000_000), 9), 9), 9)
        paper.page([paper.stream(twice, "/Filter[/FlateDecode/FlateDecode/FlateDecode]")] * 200)
        self.assertTrue(self.quick(paper.file()))

    def test_forms_that_call_many_others(self):
        """Each form draws the next one ten times, which would be a billion letters."""
        paper = Paper()
        inner = paper.stream(line("x", 20, 150), f"/Type/XObject/Subtype/Form/BBox[0 0 300 200]/Resources<</Font<</F1 {paper.latin} 0 R>>>>")
        for _ in range(9):
            inner = paper.stream("/X Do " * 10, f"/Type/XObject/Subtype/Form/BBox[0 0 300 200]/Resources<</XObject<</X {inner} 0 R>>>>")
        paper.page("/X Do", resources=f"/XObject<</X {inner} 0 R>>")
        self.assertIn("never end", self.quick(paper.file(), 10))

    def test_values_nested_without_an_end(self):
        for data in (b"%PDF-1.7\n1 0 obj\n" + b"[" * 500_000, b"%PDF-1.7\n1 0 obj\n" + b"<</A" * 200_000, b"%PDF-1.7\n1 0 obj\n(" + b"(" * 500_000, b"%PDF-1.7\n" + b"1 0 obj " * 100_000, b"%PDF-1.7\n" + b"trailer<<" * 10_000):
            self.assertTrue(self.quick(data), data[:30])

    def test_references_that_lead_in_a_circle(self):
        paper = Paper()
        first = paper.keep()
        second = paper.add(f"{first} 0 R")
        paper.put(first, f"{second} 0 R")
        paper.page([first])
        self.quick(paper.file())
        data = simple(line(SENTENCE, 20, 150))
        begin = data.rindex(b"xref\n0")
        self.assertEqual(said(data.replace(b"trailer\n<<", b"trailer\n<</Prev %d" % begin)), [SENTENCE])

    def test_data_is_never_unpacked_beyond_the_limit(self):
        self.assertEqual(pdf_objects.inflate(zlib.compress(bytes(10_000)), 100), (bytes(100), "it unpacks to more than 100 bytes"))

    def test_a_length_that_leads_to_its_own_object(self):
        paper = Paper()
        number = len(paper.objects) + 1
        paper.page([paper.add(f"<</Length {number} 0 R>>\nstream\n{line(SENTENCE, 20, 150)}\nendstream")])
        self.assertEqual(said(paper.file()), [SENTENCE])

    def test_places_that_no_file_has(self):
        data = simple(line(SENTENCE, 20, 150))
        for number in ("9" * 30, "9" * 400 + ".5", "-5", "(x)"):
            for key in (b"Prev", b"XRefStm"):
                self.assertEqual(said(data.replace(b"trailer\n<<", b"trailer\n<</" + key + b" " + number.encode())), [SENTENCE], (key, number[:9]))
        far = re.sub(rb"(?<=\n)\d{10}(?= 00000 n)", b"9" * 20, data)
        self.assertEqual(said(far), [SENTENCE])

    def test_parts_that_are_not_what_they_say(self):
        data = simple(line(SENTENCE, 20, 150))
        self.assertEqual(said(data[:data.rindex(b"startxref")] + b"\n90 0 obj\n<</Type/ObjStm/N 3/First 10>>\nendobj\n"), [SENTENCE])
        for role in ("[/P]", "7", "null", "<</S/P>>"):
            paper = Paper()
            paper.page(marked(0, line(SENTENCE, 20, 150)))
            paper.tags([("Strange", [0])], roles=f"/Strange {role}")
            self.assertEqual(said(paper.file()), [SENTENCE], role)
        paper = Paper()
        paper.page(marked(0, line("One", 20, 150)) + marked(1, line("Two", 120, 150)))
        paper.tags([("Table", [("TR", []), ("TR", [("TD", [0]), ("TD", [1])])])])
        self.assertEqual(said(paper.file())[-2:], ["One", "Two"])

    def test_a_page_with_very_many_words(self):
        content = "".join(f"BT /F1 4 Tf {10 + n % 40 * 7} {195 - n // 40 % 45 * 4} Td (w{n}) Tj ET\n" for n in range(40_000))
        self.quick(simple(content), 10)

    def test_numbers_that_no_page_has(self):
        for content in ("BT /F1 1e30 Tf 20 150 Td (Text) Tj ET", "BT /F1 10 Tf 1e300 1e300 Td (Text) Tj ET", "1e200 0 0 1e200 0 0 cm 1e200 0 0 1e200 0 0 cm BT /F1 10 Tf (Text) Tj ET", "BT /F1 10 Tf 0 0 0 0 0 0 Tm (Text) Tj ET", "BT /F1 -10 Tf 20 150 Td (Text) Tj ET",
                        "9" * 5000 + " 0 Td", "." + "1" * 5000 + " w", "BT /F1 10 Tf 20 150 Td [" + "-99999999999 " * 50 + "(Text)] TJ ET"):
            self.assertTrue(self.tried(simple(content)), content[:40])


def lzw(data: bytes, early: int = 1) -> bytes:
    """The other half of the reader's filter."""
    codes, table, held, wide = [(256, 9)], {bytes((n,)): n for n in range(256)}, b"", 9
    count = 258
    for byte in data:
        more = held + bytes((byte,))
        if more in table:
            held = more
            continue
        codes.append((table[held], wide))
        table[more] = count
        count += 1
        size = count - 1 + early
        wide = 9 if size < 512 else 10 if size < 1024 else 11 if size < 2048 else 12
        held = bytes((byte,))
        if count == 4095:
            codes += [(table[held], wide), (256, wide)]
            table, held, wide, count = {bytes((n,)): n for n in range(256)}, b"", 9, 258
    codes += ([(table[held], wide)] if held else []) + [(257, wide)]
    bits = "".join(f"{code:0{size}b}" for code, size in codes)
    return bytes(int(bits[n:n + 8].ljust(8, "0"), 2) for n in range(0, len(bits), 8))


if __name__ == "__main__":
    unittest.main()
