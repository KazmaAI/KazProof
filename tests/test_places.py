"""Places in words: every kind of place that the readers write, in English and Arabic."""
from __future__ import annotations

from pathlib import Path
import re
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests")]

from kazproof.report.places import WORDS, inside, split

KNOWN = (
    (":12", "line 12", "السطر 12"), (":12-14", "lines 12 to 14", "الأسطر من 12 إلى 14"), ("page 3 box 60 62 535 405", "page 3", "الصفحة 3"), ("page 3", "page 3", "الصفحة 3"), ("box 1 2 3 4", "a part of the picture", "جزء من الصورة"),
    ("page 1 box 72 700 200 726; page 2 box 72 60 120 72", "page 1; page 2", "الصفحة 1؛ الصفحة 2"), ("page 1 box 1 2 3 4; page 1 box 5 6 7 8", "page 1", "الصفحة 1"),
    ("word/document.xml /body/p[6]", "paragraph 6", "الفقرة 6"), ("word/document.xml /body/tbl[1]/tr[2]/tc[2]/p[1]", "table 1, row 2, cell 2", "الجدول 1، الصف 2، الخلية 2"),
    ("word/document.xml /body/tbl[1]/tr[2]/tc[2]/p[3]", "table 1, row 2, cell 2, paragraph 3", "الجدول 1، الصف 2، الخلية 2، الفقرة 3"),
    ("word/document.xml /body/sdt[1]/sdtContent/p[1]", "content control 1, paragraph 1", "عنصر التحكم بالمحتوى 1، الفقرة 1"), ("word/document.xml /body/p[1]/r[2]/drawing[1]/inline[1]/docPr[1]/@descr", "paragraph 1, picture", "الفقرة 1، صورة"),
    ("word/document.xml /body/p[1]/r[2]/drawing[1]/inline[1]/graphic/graphicData/chart[1]", "paragraph 1, chart", "الفقرة 1، مخطط بياني"), ("word/document.xml /body/p[2]/oMath[1]", "paragraph 2, formula", "الفقرة 2، معادلة"),
    ("word/footnotes.xml /footnotes/footnote[3]/p[1]", "a footnote", "حاشية سفلية"), ("word/diagrams/data1.xml /ptLst[1]/pt[3]/t[1]/p[1]", "diagram", "رسم تخطيطي"), ("word/document.xml", "the whole document", "المستند كله"),
    ("word/header1.xml", "a header", "رأس الصفحة"), ("word/styles.xml", "a part of the file", "جزء من الملف"), ("word/document.xml /body/new[1]", "a part of the file", "جزء من الملف"),
    ("word/document.xml /body/p[3]; word/document.xml /body/p[4]; and 3 more", "paragraph 3; paragraph 4; more places: 3", "الفقرة 3؛ الفقرة 4؛ مواضع أخرى: 3"),
    ("page 2 ppt/slides/slide2.xml /cSld/spTree/sp[2]/txBody/p[1]", "slide 2, text box 2, paragraph 1", "الشريحة 2، مربع النص 2، الفقرة 1"), ("slide 2 ppt/slides/slide2.xml", "slide 2", "الشريحة 2"),
    ("page 1 ppt/slides/slide1.xml /cSld/spTree/graphicFrame[1]/graphic/graphicData/tbl[1]/tr[2]/tc[2]/txBody/p[1]", "slide 1, table 1, row 2, cell 2", "الشريحة 1، الجدول 1، الصف 2، الخلية 2"),
    ("slide 3 ppt/presentation.xml /sldIdLst[1]/sldId[3]", "slide 3", "الشريحة 3"), ("page 1 ppt/slides/slide1.xml /cSld/spTree/sp[1]/txBody/p[1]; slide 2 ppt/slides/slide2.xml /cSld/spTree/sp[1]/txBody/p[1]", "slide 1, text box 1, paragraph 1; slide 2, text box 1, paragraph 1", "الشريحة 1، مربع النص 1، الفقرة 1؛ الشريحة 2، مربع النص 1، الفقرة 1"),
    ("Prices!B7", "sheet Prices, cell B7", "ورقة العمل Prices، الخلية B7"), ("'Price list; new'!A1:C1", "sheet Price list; new, cells A1 to C1", "ورقة العمل Price list; new، الخلايا من A1 إلى C1"), ("الأسعار!B4", "sheet الأسعار, cell B4", "ورقة العمل الأسعار، الخلية B4"),
    ("Prices!B4; Prices!B5", "sheet Prices, cell B4; sheet Prices, cell B5", "ورقة العمل Prices، الخلية B4؛ ورقة العمل Prices، الخلية B5"), ("Prices!B4 xl/drawings/drawing1.xml /twoCellAnchor[3]/sp[1]/txBody/p[1]", "sheet Prices, cell B4, text box", "ورقة العمل Prices، الخلية B4، مربع نص"),
    ("the file", "the whole file", "الملف كله"), ("line 32", "line 32", "السطر 32"),
)
bare = lambda text: text and re.sub("[\u2066-\u2069]", "", text)  # noqa: E731


class PlaceTests(unittest.TestCase):
    def test_every_kind_in_both_languages(self):
        for stored, english, arabic in KNOWN:
            with self.subTest(stored):
                self.assertEqual((inside(stored, "en"), bare(inside(stored, "ar"))), (english, arabic))

    def test_what_is_not_known_gives_nothing(self):
        for text in ("", "retention.days", "Prices", "page", "page 3 and more", "2026-12-24T10:12:14Z", "word/document.xml /body/p[1] or so", "*", "box 1 2 3", "https://help.test:443/a", "page 3; "):
            self.assertIsNone(inside(text, "en"), text)
            self.assertIsNone(split(text, "ar"), text)

    def test_the_document_stands_apart(self):
        for file, stored in (("help/loans.md", ":5"), ("policy/My rules.v2.docx", " word/document.xml /body/p[6]"), ("help/a.pdf.pdf", " page 3 box 60 62 535 405"), ("policy/كتاب.xlsx", " 'Price list'!B7"), ("policy/a page 3.docx", " word/document.xml /body/p[1]")):
            for language in ("en", "ar"):
                self.assertEqual(split(file + stored, language), (file, inside(stored.strip(), language)), file)
        for text in ("help/loans.md", "help/loans.docx", "Loans take 5 days: 12", "10:12", "help/a.docx is new"):
            self.assertIsNone(split(text, "en"), text)

    def test_both_languages_have_the_same_blanks(self):
        for key, (english, arabic) in WORDS.items():
            self.assertEqual(english.count("{}"), arabic.count("{}"), key)
            self.assertRegex(arabic, "[\u0600-\u06ff]")


if __name__ == "__main__":
    unittest.main()
