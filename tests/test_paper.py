"""Reports for paper: the order and shape of signs, the fonts, the pages and the file itself."""
from __future__ import annotations

from collections import Counter
from contextlib import redirect_stderr
from dataclasses import replace
import io
import json
from pathlib import Path
import re
import struct
import sys
import tempfile
import unicodedata
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests")]

from kazproof.domain.errors import InvalidInput
from kazproof.report import bidi, document as d, fonts, pages, pdf, view
from kazproof.report.compose import Composer
from kazproof.report.texts import Words
from kazproof.report.typeset import Press, Setter, Span, Style, clean
from support import invented, papers, typeface
import test_report

SHAPES = {"isolated": 0, "final": 1, "initial": 2, "medial": 3}


class OrderTests(unittest.TestCase):
    def test_against_another_program(self):
        rows = json.loads((ROOT / "tests" / "fixtures" / "bidi.json").read_text(encoding="utf-8"))["rows"]
        self.assertGreater(len(rows), 250)
        for text, base, expected in rows:
            found = bidi.levels(text, base)
            for n in range(len(text) - 1, -1, -1):  # blanks at the end of a line, and before a tab
                if unicodedata.bidirectional(text[n]) in ("S", "B"):
                    found[n] = base
                    stop = n
                    while stop and unicodedata.bidirectional(text[stop - 1]) in ("WS", "LRI", "RLI", "FSI", "PDI", "BN"):
                        stop -= 1
                        found[stop] = base
            stop = len(text)
            while stop and unicodedata.bidirectional(text[stop - 1]) in ("WS", "LRI", "RLI", "FSI", "PDI", "BN", "S", "B"):
                stop -= 1
                found[stop] = base
            self.assertEqual(bidi.order(found), expected, (text, base))

    def test_a_mark_goes_with_its_bracket(self):
        self.assertEqual(bidi.levels("א (ב)\u0301 a", 0), [1, 1, 1, 1, 1, 1, 0, 0])

    def test_brackets_that_mean_the_same(self):
        for text in ("א(ב)c", "א\u2329ב\u232ac", "א\u3008ב\u232ac", "א\u2329ב\u3009c"):
            self.assertEqual(bidi.levels(text, 0), [1, 1, 1, 1, 0], ascii(text))

    def test_brackets_that_are_nested_too_deep(self):
        """The Unicode annex gives up at the 64th, so that nobody has to count without an end."""
        for depth, closing in ((63, 1), (64, 0)):
            self.assertEqual(bidi.levels("א" + "(" * depth + "ב" + ")" * depth + "c", 0)[depth + 2:], [closing] * depth + [0])

    def test_a_mark_behind_an_isolate(self):
        self.assertEqual(bidi.levels("a \u2067ב\u2069\u0301 c", 0), [0, 0, 0, 1, 0, 0, 0, 0])
        self.assertEqual(bidi.levels("א \u2066b\u2069\u0301 ג", 1), [1, 1, 1, 2, 1, 1, 1, 1])

    def test_only_text_to_the_right_needs_no_work(self):
        self.assertEqual(bidi.levels("plain (text) 12, 3", 0), [0] * 18)
        self.assertEqual(bidi.order([]), [])

    def test_brackets_and_turned_signs(self):
        self.assertEqual(len(bidi.BRACKETS), 64)
        self.assertTrue(all(unicodedata.mirrored(x) for pair in bidi.MIRRORED.items() for x in pair))
        self.assertEqual({bidi.MIRRORED[bidi.MIRRORED[x]] for x in bidi.MIRRORED}, set(bidi.MIRRORED))
        self.assertEqual("".join(bidi.MIRRORED[x] for x in "([{<«‹≤"), ")]}>»›≥")


class ShapeTests(unittest.TestCase):
    def shapes(self, text: str) -> str:
        """i for isolated, b for the begin of a word, m and e for its middle and end, and - for a sign that is part of another one."""
        found = ""
        for sign, shape in zip(text, bidi.shaped(text)):
            kind = unicodedata.decomposition(shape).partition(" ")[0] if shape else ""
            found += "-" if not shape else {"<isolated>": "i", "<initial>": "b", "<medial>": "m", "<final>": "e"}.get(kind, "." if shape == sign else "?")
        return found

    def test_letters_join(self):
        for word, expected in (("كتب", "bme"), ("دار", "iii"), ("السجل", "ibmme"), ("بيت", "bme"), ("ورد", "iii"), ("هـ", "b."), ("يومًا", "bebe.i"), ("ء", "i"), ("شيء", "bei"), ("abc", "..."), ("ب1ب", "i.i"), ("پچ", "be")):
            with self.subTest(word=word):
                self.assertEqual(self.shapes(word), expected.replace("bebe.i", "beb.e"))

    def test_lam_and_alef_are_one_sign(self):
        for word, expected in (("لا", "i-"), ("بلا", "be-"), ("الآن", "ii-i"), ("لأ", "i-"), ("لَا", "i.-"), ("كلّا", "bme.-"[:2] + ".-")):
            with self.subTest(word=word):
                self.assertEqual(self.shapes(word), expected if word != "كلّا" else "be.-")
        self.assertEqual([hex(ord(x)) for x in bidi.shaped("بلا") if x], ["0xfe91", "0xfefc"])

    def test_signs_that_only_steer(self):
        self.assertEqual(self.shapes("ب\u200cب"), "i.i")
        self.assertEqual(self.shapes("ب\u200d"), "b.")
        self.assertEqual(self.shapes("ب\u064eب"), "b.e")
        self.assertEqual(self.shapes("ب\u2069ب"), "i.i")

    def test_each_letter_has_the_shapes_that_unicode_lists(self):
        for code in range(0xFE80, 0xFEF5):
            kind, base = unicodedata.decomposition(chr(code)).split(" ", 1)
            self.assertEqual(bidi.SHAPES[chr(int(base, 16))][kind[1:-1]], chr(code))


class FontTests(unittest.TestCase):
    def test_signs_widths_and_outlines(self):
        for options in ({}, {"form": 12}, {"long": False}):
            font = fonts.Font(typeface.font(**options), "x.ttf")
            self.assertEqual(set(font.signs), {*typeface.LATIN, *typeface.ARABIC})
            self.assertEqual(font.widths[font.signs[0x41]], typeface.width(0x41))
            self.assertEqual(font.bounds(font.signs[0x41]), (50, 0, typeface.width(0x41) - 50, 300 + 0x41 % 7 * 50))
            self.assertIsNone(font.bounds(font.signs[0x20]))
            self.assertEqual((font.name, font.bold, font.fixed), ("Invented", False, False))

    def test_a_subset_holds_what_was_asked(self):
        font = fonts.Font(typeface.font(), "x.ttf")
        for wanted in ("A", "zé", "é", "تب "):
            glyphs = [font.signs[ord(x)] for x in wanted]
            data, numbers = font.subset(glyphs)
            tables = {data[12 + 16 * n:16 + 16 * n]: struct.unpack_from(">3I", data, 16 + 16 * n) for n in range(struct.unpack_from(">H", data, 4)[0])}
            for tag, (total, at, size) in tables.items():
                part = data[at:at + size]
                if tag == b"head":
                    part = part[:8] + bytes(4) + part[12:]
                self.assertEqual(fonts._sum(part), total, tag)
            self.assertEqual(fonts._sum(data), 0xB1B0AFBA)
            codes = b"".join(struct.pack(">3I", ord(x), ord(x), numbers[g]) for x, g in sorted(zip(wanted, glyphs)))
            again = fonts.Font(self.with_signs(data, codes, len(wanted)), "y.ttf")
            for glyph in glyphs:
                self.assertEqual(again.widths[numbers[glyph]], font.widths[glyph])
                self.assertEqual(again.bounds(numbers[glyph]), font.bounds(glyph))
            if "é" in wanted:
                parts = [n for _, n in fonts.Font._parts(again.outline(numbers[font.signs[0xE9]]))]
                self.assertEqual([again.outline(n) for n in parts], [font.outline(font.signs[c]) for c in (0x65, 0xB4)])
            self.assertLess(len(data), 1600)

    @staticmethod
    def with_signs(data: bytes, codes: bytes, count: int) -> bytes:
        tables = {data[12 + 16 * n:16 + 16 * n].decode(): data[struct.unpack_from(">I", data, 20 + 16 * n)[0]:][:struct.unpack_from(">I", data, 24 + 16 * n)[0]] for n in range(struct.unpack_from(">H", data, 4)[0])}
        return fonts._file({**tables, "cmap": struct.pack(">HHHHI", 0, 1, 3, 10, 12) + struct.pack(">HHIII", 12, 0, 16 + len(codes), 0, count) + codes})

    def test_the_first_of_a_collection(self):
        one = typeface.font()
        moved = bytearray(b"ttcf" + struct.pack(">III", 0x10000, 1, 16) + one)
        for n in range(struct.unpack_from(">H", one, 4)[0]):
            at = struct.unpack_from(">I", one, 20 + 16 * n)[0]
            struct.pack_into(">I", moved, 16 + 20 + 16 * n, at + 16)
        self.assertEqual(fonts.Font(bytes(moved), "x.ttc").signs, fonts.Font(one, "x.ttf").signs)

    def test_rights(self):
        for rights, embeddable, divisible in ((0, True, True), (4, True, True), (8, True, True), (2, False, True), (0x100, True, False), (0x200, False, True), (6, True, True)):
            font = fonts.Font(typeface.font(rights=rights), "x.ttf")
            self.assertEqual((font.embeddable, font.divisible), (embeddable, divisible), rights)
        whole = fonts.Font(typeface.font(rights=0x100), "x.ttf")
        self.assertEqual(whole.subset([5, 9]), (whole.data, {5: 5, 9: 9}))
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder, "kept.ttf")
            path.write_bytes(typeface.font(rights=2))
            with self.assertRaisesRegex(InvalidInput, "kept.ttf may not be embedded"):
                fonts.Shelf([path], [])

    def test_damaged_files_are_refused(self):
        good = typeface.font([*range(0x20, 0x7F), 0xE9, 0xB4])
        for size in range(0, len(good), 7):
            with self.assertRaises(InvalidInput):
                fonts.Font(good[:size], "cut.ttf")
        count = 0
        for at in range(0, len(good), 3):
            for value in (0, 0xFF):
                data = bytearray(good)
                data[at] = value
                try:
                    font = fonts.Font(bytes(data), "odd.ttf")
                    font.subset(set(font.signs.values()))
                    [font.bounds(g) for g in font.signs.values()]
                    font.name
                except InvalidInput:
                    count += 1
                except struct.error:
                    self.fail(f"byte {at} set to {value}")
        self.assertGreater(count, 40)
        for data in (b"", b"OTTO" + good[4:], b"%PDF-1.7", b"\0" * 100):
            with self.assertRaisesRegex(InvalidInput, "no TrueType font|damaged"):
                fonts.Font(data, "x.otf")

    def test_a_list_of_signs_without_order(self):
        """It would name the same signs again and again, which takes for ever."""
        good = typeface.font(range(0x40, 0x60), form=12)
        at = good.index(struct.pack(">3I", 0x41, 0x41, 2))
        for wrong in (struct.pack(">3I", 0x40, 0x41, 2), struct.pack(">3I", 0x41, 0x40, 2), struct.pack(">3I", 0x41, 0xFFFFFFFF, 2)):
            with self.assertRaisesRegex(InvalidInput, "no order"):
                fonts.Font(good[:at] + wrong + good[at + 12:], "x.ttf")
        self.assertEqual(len(fonts.Font(good[:at] + struct.pack(">3I", 0x41, 0x41, 999) + good[at + 12:], "x.ttf").signs), 31)
        good = typeface.font([0x41, 0x43, 0x45])
        at = good.index(struct.pack(">4H", 0x41, 0x43, 0x45, 0xFFFF))
        with self.assertRaisesRegex(InvalidInput, "no order"):
            fonts.Font(good[:at] + struct.pack(">4H", 0x43, 0x43, 0x45, 0xFFFF) + good[at + 8:], "x.ttf")

    def test_a_file_that_is_too_large(self):
        with tempfile.TemporaryDirectory() as folder:
            path, = [typeface.save(Path(folder))[0]]
            with patch.object(fonts, "LIMIT", path.stat().st_size):
                fonts.load(path)
            with patch.object(fonts, "LIMIT", path.stat().st_size - 1), self.assertRaisesRegex(InvalidInput, "plain.ttf is too large for a font"):
                fonts.load(path)

    def test_signs_that_belong_together_come_from_one_font(self):
        with tempfile.TemporaryDirectory() as folder:
            for name, signs in (("one", "a"), ("two", "b"), ("both", "ab")):
                Path(folder, f"{name}.ttf").write_bytes(typeface.font(map(ord, signs), name=name))
            shelf = fonts.Shelf([Path(folder, f"{x}.ttf") for x in ("one", "two", "both")], [])
            self.assertEqual([shelf.pick(x, "regular").name for x in ("a", "b", "ab")], ["one", "two", "both"])

    def test_which_font_is_taken(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            given = typeface.save(root)
            shelf = fonts.Shelf(given, [])
            self.assertEqual([shelf.pick("a", style).name for style in ("regular", "bold", "mono")], ["Invented-plain", "Invented-bold", "Invented-code"])
            self.assertIsNone(shelf.pick("語", "regular"))
            system = root / "system" / "deep"
            system.mkdir(parents=True)
            (system / "DejaVuSans.ttf").write_bytes(typeface.font(range(0x20, 0x7F), name="First"))
            (system / "tahoma.ttf").write_bytes(typeface.font([*range(0x20, 0x7F), 0x8A9E], name="Lender"))
            (system / "NotoSans-Regular.ttf").write_bytes(b"no font at all")
            (system / "segoeui.ttf").write_bytes(typeface.font([0x8A9E], name="Kept", rights=2))
            shelf = fonts.Shelf([], [root / "absent", root / "system"])
            self.assertEqual([shelf.pick("a", style).name for style in ("regular", "bold", "mono")], ["First"] * 3)
            self.assertEqual(shelf.pick("語", "regular").name, "Lender")
            self.assertIsNone(shelf.pick("ü", "regular"))


class PaperCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.folder.cleanup)
        cls.given = typeface.save(Path(cls.folder.name))

    def shelf(self) -> fonts.Shelf:
        return fonts.Shelf(self.given, [])

    def papers(self, report: view.Report) -> dict[str, papers.Paper]:
        return {name: papers.Paper(data) for name, data in pages.pdf(report, ("en", "ar"), self.shelf()).items()}


class LineTests(PaperCase):
    def drawn(self, text: str, base: int = 0) -> str:
        """The signs as they are painted, from left to right, not the letters that they stand for."""
        press = Press(self.shelf())
        line, = Setter(press, "rtl" if base else "ltr", {}).set([Span(clean(text), Style("regular", 10))], 1000.0, base)
        shapes = [{f"{number:04X}": next(chr(c) for c, g in used.font.signs.items() if g == glyph) for (glyph, _), number in used.known.items()} for used in press.used]
        return "".join(shapes[r.font][c] for r in sorted(line.runs, key=lambda r: r.x) for c in re.findall("....", r.codes))

    def set(self, text: str, base: int = 0, width: float = 1000.0) -> list[tuple[str, list]]:
        press = Press(self.shelf())
        lines = Setter(press, "rtl" if base else "ltr", {}).set([Span(clean(text), Style("regular", 10))], width, base)
        self.sizes = [x.width for x in lines]
        letters = [{f"{number:04X}": known for (_, known), number in used.known.items()} for used in press.used]
        return [("".join(letters[r.font][c] for r in sorted(line.runs, key=lambda r: r.x) for c in re.findall("....", r.codes)), line.runs) for line in lines]

    def test_what_stands_where(self):
        self.assertEqual([x for x, _ in self.set("Kept (30 days).")], ["Kept (30 days)."])
        self.assertEqual([x for x, _ in self.set("سنة (30).", 1)], [".)30( ةنس"], "what is drawn as `(` stands for a `)`")
        self.assertEqual([x for x, _ in self.set("سنة plan-7: 30%", 1)], ["plan-7: 30% ةنس"])

    def test_a_turned_bracket_is_copied_as_it_was(self):
        """It is drawn as `(`, and stands for the `)` of the text."""
        for text, drawn, copied in (("بب (30) <", "> (30) ﺐﺑ", "< )30( بب"), ("a (b) <", "a (b) <", "a (b) <")):
            base = int(text[0] == "ب")
            self.assertEqual((self.drawn(text, base), [x for x, _ in self.set(text, base)]), (drawn, [copied]))

    def test_blanks_at_the_end_take_no_room(self):
        for text, base in (("aa bb cc", 0), ("بب دد رر", 1), ("aa bb رر", 0)):
            words = text.split()
            self.set(" ".join(words[:2]), base)
            room = self.sizes[0]
            lines = [x for x, _ in self.set(text, base, room)]
            self.assertEqual([sorted(x) for x in lines], [sorted(" ".join(words[:2])), sorted(words[2])], text)
            self.assertAlmostEqual(self.sizes[0], room)
        for text in ("ab", "ab  ", d.Name("ab "), "ab\u00a0"):
            for runs in ("ltr", "rtl"):
                line, = Setter(Press(self.shelf()), runs, {}).lines((text,), Style("regular", 10), 1000.0)
                self.assertAlmostEqual(line.width, (typeface.width(0x61) + typeface.width(0x62)) / 100)
                self.assertEqual(line.runs[0].x, 0.0)

    def test_lines_without_blanks(self):
        """Chinese and Japanese lines end anywhere, but no line begins with a full stop."""
        folder = Path(self.folder.name)
        (folder / "far.ttf").write_bytes(typeface.font([*typeface.LATIN, *map(ord, "日本語。")], fixed=True))
        lines = Setter(Press(fonts.Shelf([folder / "far.ttf"], [])), "ltr", {}).set([Span("日本語。日本語。", Style("regular", 10))], 18.5, 0)
        self.assertEqual([round(x.width / 6) for x in lines], [2, 3, 3])

    def test_neighbours_share_a_link(self):
        setter = Setter(Press(self.shelf()), "ltr", {})
        one, two = d.Link(("ab cd",), "one"), d.Link(("ef",), "two")
        line, = setter.lines(("x ", one, two, " y ", d.Link(("z",), "one")), Style("regular", 10), 1000.0)
        self.assertEqual([x.anchor for _, _, x in line.links], ["one", "two", "one"])
        self.assertAlmostEqual(line.links[0][1], line.links[1][0])
        self.assertAlmostEqual(line.links[0][1] - line.links[0][0], sum(typeface.width(ord(x)) for x in "ab cd") / 100)

    def test_lines_end_between_words(self):
        for text, base in (("one two three four five six seven eight nine ten " * 4, 0), ("سنة يوم شهر أسبوع ساعة دقيقة " * 6, 1)):
            for width in (60.0, 100.0, 170.0):
                lines = [x[::-1] if base else x for x, _ in self.set(text, base, width)]
                self.assertEqual(" ".join(x.strip() for x in lines).split(), [clean(w) for w in text.split()])
                self.assertLessEqual(max(self.sizes), width + 0.01)
                self.assertGreater(min(self.sizes[:-1]), width - 60)

    def test_a_long_word_is_cut(self):
        lines = [x for x, _ in self.set("x" * 90, 0, 100.0)]
        self.assertEqual("".join(lines), "x" * 90)
        self.assertLessEqual(max(self.sizes), 100.01)
        self.assertEqual(["".join(x for x, _ in self.set("ab", 0, 1.0))], ["ab"])
        self.assertEqual([x for x, _ in self.set("q\u0301" * 3, 0, 6.0)], ["q\u0301"] * 3)

    def test_dates_and_paths(self):
        self.assertEqual([x.strip() for x, _ in self.set("on 2027-01-10 well-known", 0, 62.0)], ["on", "2027-01-10", "well-known"])
        press = Press(self.shelf())
        setter = Setter(press, "ltr", {})
        lines = setter.lines((d.Code("docs/first/second/third.md"),), Style("mono", 10), 90.0)
        self.assertGreater(len(lines), 1)
        ends = [len(re.findall("....", "".join(r.codes for r in x.runs))) for x in lines]
        self.assertTrue(all("docs/first/second/third.md"[:sum(ends[:n + 1])].endswith("/") for n in range(len(ends) - 1)))
        self.assertAlmostEqual(setter.widest((d.Name("on 2027-01-10"),), Style("regular", 10)), sum(typeface.width(ord(x)) for x in "2027-01-10") / 100)
        self.assertAlmostEqual(setter.widest((d.Code("docs/firsts/two-fold words"),), Style("mono", 10)), 7 * 0.6 * 9)

    def test_marks_stand_over_their_letter(self):
        for text in ("بَّ", "ب\u0651\u064e", "ب\u064e\u0651"):
            press = Press(self.shelf())
            line, = Setter(press, "rtl", {}).set([Span(clean(text), Style("regular", 10))], 100.0, 1)
            runs = {known: r for r in line.runs for (_, known), number in press.used[0].known.items() if f"{number:04X}" == r.codes}
            letter, doubled, vowel = (runs[x] for x in ("ب", "\u0651", "\u064e"))
            self.assertGreaterEqual(doubled.rise, 0)
            self.assertGreater(vowel.rise, doubled.rise + 0.9, "a vowel stands over the sign for a doubled letter")
            middle = letter.x + (typeface.width(0xFE8F) / 2) / 100
            self.assertAlmostEqual(doubled.x + 1.0, middle, delta=0.01)
        for letter, rise in (("ب", 0.0), ("ح", -1.8)):  # Below a letter that reaches down, the mark goes deeper.
            (_, runs), = self.set(f"{letter}\u0650", 1)
            self.assertAlmostEqual(runs[1].rise, rise)

    def test_foreign_words_keep_to_themselves(self):
        press = Press(self.shelf())
        setter = Setter(press, "rtl", {})
        line, = setter.lines(("قيمة ", d.Name("(a) 1"), " ", d.Name("2 (b)"), "."), Style("regular", 10), 1000.0)
        letters = {f"{n:04X}": text for (_, text), n in press.used[0].known.items()}
        self.assertEqual("".join(letters[c] for r in line.runs for c in re.findall("....", r.codes)), ".2 (b) (a) 1 ةميق")


class PageTests(PaperCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.report = invented.report(48)
        cls.files = pages.pdf(cls.report, ("en", "ar"), fonts.Shelf(cls.given, []))
        cls.read = {n: papers.Paper(x) for n, x in cls.files.items()}

    def documents(self):
        for language in ("en", "ar"):
            composer = Composer(self.report, language)
            yield f"brief.{language}.pdf", composer.brief()
            yield f"report.{language}.pdf", composer.detailed()

    def test_nothing_is_lost(self):
        """Every letter of the document is on the pages as often as it is in the document. Only heads of tables are repeated."""
        for name, document in self.documents():
            paper = self.read[name]
            wanted: Counter[str] = Counter()

            def add(block: d.Block) -> None:
                if isinstance(block, d.Excerpt):
                    wanted.update(clean(block.text))
                    return
                if isinstance(block, d.Card):
                    for text in (block.title,):
                        wanted.update(clean(d.spoken(text, document.direction).translate({0x2068: None, 0x2069: None})))
                    for inner in block.blocks:
                        add(inner)
                    return
                for text in d.texts(block):
                    wanted.update(clean(d.spoken(text, document.direction).translate({0x2068: None, 0x2069: None})))
                if isinstance(block, d.Items):
                    wanted["•"] += len(block.rows)
            for block in document.blocks:
                add(block)
            shown = Counter(clean("".join(x.text for leaf in paper.leaves for x in leaf.shows)))
            for sign, count in wanted.items():
                if sign.isspace() or ord(sign) not in {*typeface.LATIN, *typeface.ARABIC}:
                    continue
                self.assertGreaterEqual(shown[sign], count, (name, sign))

    def test_everything_is_inside_the_page(self):
        for name, paper in self.read.items():
            for leaf in paper.leaves:
                for show in leaf.shows:
                    self.assertGreaterEqual(show.x, pdf.SIDE - 1.5, (name, show))
                    self.assertLessEqual(show.x + show.width, pdf.WIDTH - pdf.SIDE + 1.5, (name, show))
                    self.assertTrue(pdf.FOOT - 26 <= show.y <= pdf.HEIGHT - pdf.TOP, (name, show))
                body = [s for s in leaf.shows if s.size != 7.5 or s.y > pdf.FOOT]
                self.assertGreater(min(s.y for s in body), pdf.FOOT - 1)

    def test_no_words_overlap(self):
        for name, paper in self.read.items():
            for leaf in paper.leaves:
                rows: dict[float, list[papers.Show]] = {}
                for show in leaf.shows:
                    if show.width:
                        rows.setdefault(show.y, []).append(show)
                for row in rows.values():
                    row.sort(key=lambda s: s.x)
                    for a, b in zip(row, row[1:]):
                        self.assertLessEqual(a.x + a.width, b.x + 0.05, (name, a, b))

    def test_each_link_leads_somewhere(self):
        for name, paper in self.read.items():
            links = [x for leaf in paper.leaves for x in leaf.links]
            self.assertGreater(len(links), 40)
            detailed = self.read[name.replace("brief", "report")]
            for corners, anchor, other in links:
                self.assertEqual(other, name.replace("brief", "report") if "brief" in name else "")
                page, y = detailed.places[anchor]
                self.assertTrue(0 <= page < len(detailed.leaves) and pdf.FOOT < y <= pdf.HEIGHT)
                self.assertTrue(corners[0] < corners[2] and corners[1] < corners[3])

    def test_a_link_leads_to_what_it_names(self):
        paper = self.read["report.en.pdf"]
        checked = 0
        for leaf in paper.leaves:
            for corners, anchor, _ in leaf.links:
                if not anchor.startswith("e-"):
                    continue
                words = "".join(s.text for s in sorted(leaf.shows, key=lambda s: s.x) if corners[0] - 0.1 <= s.x <= corners[2] and corners[1] < s.y < corners[3])
                page, y = paper.places[anchor]
                near = "".join(s.text for s in paper.leaves[page].shows if y - 60 < s.y < y and s.x < 200)
                if words.startswith("source-"):
                    self.assertIn(words.split("/")[0], near)
                    checked += 1
        self.assertGreater(checked, 20)

    def test_heads_are_repeated(self):
        for language, word in (("en", "Statement"), ("ar", "ةرابعلا")):
            heads = [word in " ".join(leaf.rows()[:2]) for leaf in self.read[f"report.{language}.pdf"].leaves]
            self.assertIn([True, True], [heads[n:n + 2] for n in range(len(heads))], "a long table goes on with its heading")

    def test_no_title_stands_alone(self):
        for name in ("report.en.pdf", "report.ar.pdf"):
            for leaf in self.read[name].leaves:
                last = min((s for s in leaf.shows if s.y > pdf.FOOT), key=lambda s: s.y)
                self.assertLess(last.size, 9.8, (name, last))

    def test_the_brief_report_is_one_page(self):
        for report in (invented.report(0), invented.report(300, sources=3), self.report):
            files = pages.pdf(report, ("en", "ar"), self.shelf())
            self.assertEqual([len(papers.Paper(x).leaves) for n, x in files.items() if "brief" in n], [1, 1])

    def test_pages_are_numbered(self):
        for name, paper in self.read.items():  # In Arabic the number of the page stands to the right of the total.
            size = len(paper.leaves)
            for number, leaf in enumerate(paper.leaves, 1):
                foot = leaf.rows()[-1]
                self.assertIn(f"{number} / {size}" if ".en." in name else f"{size} / {number}", foot)

    def test_outline_and_properties(self):
        paper = self.read["report.en.pdf"]
        sections = [d.spoken(b.text, "ltr") for b in Composer(self.report, "en").detailed().blocks if isinstance(b, d.Heading) and b.level == 2]
        self.assertLessEqual(set(sections), set(paper.outline()))
        tree = paper.get(paper.root, "Outlines")
        self.assertIn(f"/Count {len(sections)}>>", tree)
        self.assertGreater(len(paper.outline()), 2 * len(sections))
        self.assertEqual(paper.title, "Audit report: invented <b>&| project")
        self.assertIn("/Lang(en)", paper.root)
        self.assertIn("/Direction/R2L", self.read["report.ar.pdf"].root)
        self.assertIn("/CreationDate(D:20270110080000Z)", paper.info)

    def test_a_bracket_is_measured_as_it_is_painted(self):
        """In a line to the left it is turned around, and in a font the other one of the pair can be wider."""
        setter = Setter(Press(self.shelf()), "rtl", {})
        style, text = Style("regular", 10, "0 0 0"), "ا>" * 12
        whole = setter.lines((text,), style, 10000)[0].width
        self.assertEqual([len(setter.lines((f"{text} {text}",), style, whole + room)) for room in (0.1, 30)], [2, 2])
        for line in setter.lines((f"{text} ا",), style, whole + 1):
            self.assertLessEqual(line.width, whole + 1)

    def test_nothing_in_it_can_act(self):
        for name, data in self.files.items():
            plain = re.sub(rb"(?s)\bstream\r?\n.*?\r?\nendstream", b"stream endstream", data)  # Packed bytes can look like any word. What they hold is looked at unpacked.
            self.assertLess(len(plain), len(data))
            text = plain.decode("latin-1") + "".join(about + content.decode("latin-1") for about, content in papers.Paper(data).objects.values())
            for word in ("/JavaScript", "/JS", "/Launch", "/URI", "/OpenAction", "/AA", "/EmbeddedFile", "/SubmitForm", "/RichMedia", "http"):
                self.assertNotIn(word, text, name)

    def test_the_same_report_gives_the_same_file(self):
        self.assertEqual(pages.pdf(self.report, ("en", "ar"), self.shelf()), self.files)

    def test_a_row_that_is_longer_than_a_page(self):
        long = invented.report(3)
        item = long.findings[0]
        words = " ".join(f"word{n}" for n in range(3000))
        report = replace(long, findings=(replace(item, detail=words), *long.findings[1:]))
        paper = papers.Paper(pages.pdf(report, ("en",), self.shelf())["report.en.pdf"])
        found = re.findall(r"word\d+", " ".join(row for leaf in paper.leaves for row in leaf.rows()))
        self.assertEqual(found, words.split())

    def test_totals_are_those_of_the_report(self):
        paper = self.read["brief.en.pdf"]
        rows = paper.leaves[0].rows()
        total = next(r for r in rows if r.startswith("Total") and r[-1].isdigit())
        counts = self.report.total("outstanding", "severity").counts
        self.assertEqual(total, " ".join(["Total", *(str(counts[s]) for s in ("Critical", "High", "Medium", "Low")), str(self.report.count("outstanding"))]))


class FileTests(PaperCase):
    def paper(self, *blocks: d.Block) -> papers.Paper:
        return papers.Paper(pdf.write(d.Document("en", "T", False, blocks), words=Words("en"), shelf=self.shelf(), moment=invented.MOMENT))

    def pages_of(self, paper: papers.Paper, *words: str) -> list[int]:
        return [next(n for n, leaf in enumerate(paper.leaves) if any(word in row.split() for row in leaf.rows())) for word in words]

    def test_what_belongs_together_stays_together(self):
        """At whatever height it begins."""
        divided = set()
        for above in range(24):
            before = tuple(d.Paragraph((f"before{n}",)) for n in range(36 + above % 4)) + (d.Items(tuple((f"item{n}",) for n in range(above // 4))),)
            card = d.Card(("title",), (d.Paragraph(("first",)), d.Paragraph(("second",))), "c-1", "high")
            for blocks, words in (((card,), ("title", "first", "second")), ((d.Heading(3, "title"), d.Paragraph(("first",))), ("title", "first"))):
                pages = set(self.pages_of(self.paper(*before, *blocks), *words))
                self.assertEqual(len(pages), 1, (above, words))
                divided |= pages
            paper = self.paper(*before, d.Paragraph((" ".join(f"line{n} " + "y " * 95 for n in range(1, 5)),)))
            shown = [sum(any(x.startswith(("line", "y")) for x in row.split()) for row in leaf.rows()) for leaf in paper.leaves]
            self.assertNotIn(1, shown, f"one line of a paragraph alone, {above}")
            divided.add(tuple(x for x in shown if x))
        self.assertGreater(len(divided), 4, "the end of the page fell on different places")

    def test_a_cell_that_is_longer_than_a_page(self):
        words = [f"word{n}" for n in range(1500)]
        paper = self.paper(d.Table((("A",), ("B",)), (d.Row((("one",), (" ".join(words),))), d.Row((("two",), ("end",))))))
        self.assertEqual([x for leaf in paper.leaves for row in leaf.rows() for x in row.split() if x.startswith("word")], words)
        self.assertGreater(len(paper.leaves), 2)
        self.assertTrue(all(leaf.rows()[0 if n else 1].split() == ["A", "B"] for n, leaf in enumerate(paper.leaves)))
        self.assertGreater(min(s.y for leaf in paper.leaves for s in leaf.shows if s.text.startswith("word")), pdf.FOOT)

    def test_a_narrow_column_has_room_for_its_words(self):
        table = d.Table((("A",), ("B",)), (d.Row((("Documentation",), ("x " * 200,))),), widths=(4, 96))
        self.assertIn("Documentation", self.paper(table).text)
        crowded = d.Table(tuple((str(n),) for n in range(9)), (d.Row(tuple(("Documentation" * 2,) for _ in range(9))),))
        rows = "".join(x.text for x in self.paper(crowded).leaves[0].shows)
        self.assertEqual(rows.count("D"), 18, "words are divided if nothing else helps, and never lost")

    def test_the_first_column_is_where_reading_begins(self):
        for language, right in (("en", False), ("ar", True)):
            data = pdf.write(d.Document(language, "T", False, (d.Table((("1",), ("2",)), (d.Row((("33",), ("44",))),)),)), words=Words(language), shelf=self.shelf(), moment=invented.MOMENT)
            at = {s.text: s.x for s in papers.Paper(data).leaves[0].shows}
            self.assertEqual((at["1"] > at["2"], at["33"] > at["44"]), (right, right))

    def test_the_last_row_of_totals_stands_out(self):
        table = d.Table((("A",), ("B",)), (d.Row((("one",), ("1",))), d.Row((("all",), ("2",)))), numbers=(1,), totals=True)
        style = {s.text: s.font for s in self.paper(table).leaves[0].shows}
        self.assertEqual((style["all"], style["2"], style["one"] == style["1"]), (style["A"], style["A"], True))
        self.assertNotEqual(style["one"], style["A"])

    def test_code_runs_to_the_right_in_every_language(self):
        data = pdf.write(d.Document("ar", "T", False, (d.Excerpt("سنة a\nsecond"),)), words=Words("ar"), shelf=self.shelf(), moment=invented.MOMENT)
        self.assertIn("ةنس a", papers.Paper(data).text)

    def test_arabic_prose_begins_at_the_right(self):
        """A passage in Arabic is not code, also in an English report."""
        for language in ("ar", "en"):
            leaf = papers.Paper(pdf.write(d.Document(language, "T", False, (d.Excerpt("سنة\nسنة سنة سنة"),)), words=Words(language), shelf=self.shelf(), moment=invented.MOMENT)).leaves[0]
            ends = {round(max(s.x + s.width for s in leaf.shows if round(s.y) == y)) for y in {round(s.y) for s in leaf.shows if "ةنس" in s.text}}
            self.assertEqual(len(ends), 1, ends)

    def test_a_very_wide_sign(self):
        """Numbers of a PDF have no exponent."""
        show, = (s for s in self.paper(d.Paragraph((d.Name(chr(typeface.WIDE)),))).leaves[0].shows if s.text == chr(typeface.WIDE))
        self.assertAlmostEqual(show.width, 12.345 * show.size, delta=0.1)

    def test_signs_beyond_the_first_plane(self):
        folder = Path(self.folder.name)
        (folder / "far.ttf").write_bytes(typeface.font([*typeface.LATIN, 0x1F600], form=12))
        data = pdf.write(d.Document("en", "T \U0001f600", False, (d.Paragraph((d.Name("a\U0001f600b"),)),)), words=Words("en"), shelf=fonts.Shelf([folder / "far.ttf"], []), moment=invented.MOMENT)
        paper = papers.Paper(data)
        self.assertEqual((paper.title, "a\U0001f600b" in paper.text), ("T \U0001f600", True))


class MissingTests(PaperCase):
    def test_signs_without_a_font_are_told(self):
        for language in ("en", "ar"):
            paper = papers.Paper(pages.pdf(invented.report(24), (language,), self.shelf())[f"report.{language}.pdf"])
            self.assertIn("[U+65E5][U+672C]", paper.text)
            self.assertIn("No font on this computer has 6 signs." if language == "en" else "زاهجلا اذه", " ".join(paper.leaves[0].rows()))
        clear = d.Document("en", "T", False, (d.Paragraph((d.Name("مرحبا \u200d\u00ad é"),)),))
        self.assertNotIn("No font", papers.Paper(pdf.write(clear, words=Words("en"), shelf=self.shelf(), moment=invented.MOMENT)).text)

    def test_one_missing_sign(self):
        document = d.Document("en", "T", False, (d.Paragraph((d.Name("a語b"),)),))
        paper = papers.Paper(pdf.write(document, words=Words("en"), shelf=self.shelf(), moment=invented.MOMENT))
        self.assertIn("a[U+8A9E]b", paper.text)
        self.assertIn("No font on this computer has one sign.", paper.text)

    def test_wherever_it_stands(self):
        for title, *blocks in (("語", d.Paragraph(("a",))), ("T", d.Excerpt("語")), ("T", d.Card(("a",), (d.Excerpt("語"),))), ("T", d.Paragraph((d.Quote("語"),))), ("T", d.Paragraph((d.Code("語"),)))):
            paper = papers.Paper(pdf.write(d.Document("en", title, False, tuple(blocks)), words=Words("en"), shelf=self.shelf(), moment=invented.MOMENT))
            self.assertIn("No font on this computer has one sign.", paper.text)
            self.assertGreaterEqual(paper.text.count("[U+8A9E]"), 2)

    def test_a_font_with_letters_that_cannot_be_joined(self):
        folder = Path(self.folder.name)
        (folder / "plain-arabic.ttf").write_bytes(typeface.font([*typeface.LATIN, *(x for x in typeface.ARABIC if x < 0xFE70)]))
        with self.assertRaisesRegex(InvalidInput, "no font was found that can write this report in Arabic"):
            pages.pdf(invented.report(3), ("ar",), fonts.Shelf([folder / "plain-arabic.ttf"], []))

    def test_scripts_that_need_more_than_a_font(self):
        folder = Path(self.folder.name)
        (folder / "hindi.ttf").write_bytes(typeface.font([*typeface.LATIN, *range(0x900, 0x980)]))
        document = d.Document("en", "T", False, (d.Paragraph((d.Quote("हिन्दी", "hi"),)),))
        paper = papers.Paper(pdf.write(document, words=Words("en"), shelf=fonts.Shelf([folder / "hindi.ttf"], []), moment=invented.MOMENT))
        self.assertIn("does not join the letters", paper.text)

    def test_a_report_without_letters_is_not_written(self):
        folder = Path(self.folder.name)
        (folder / "latin.ttf").write_bytes(typeface.font(typeface.LATIN))
        shelf = fonts.Shelf([folder / "latin.ttf"], [])
        self.assertEqual(len(pages.pdf(invented.report(3), ("en",), shelf)), 2)
        with self.assertRaisesRegex(InvalidInput, "no font was found that can write this report in Arabic.*--font"):
            pages.pdf(invented.report(3), ("ar",), shelf)
        with self.assertRaisesRegex(InvalidInput, "in English"):
            pages.pdf(invented.report(3), ("en",), fonts.Shelf([], []))


class CommandTests(test_report.Cases):
    def test_write_with_named_fonts(self):
        config = self.config
        self.step(test_report.SCENARIOS["the Regulated plan gets 14 days as well"])
        given = typeface.save(self.base)
        named = [x for path in given for x in ("--font", path)]
        folder = self.base / "paper"
        result = self.run_json("report", config, "--format", "pdf", "--in", "en", "--in", "ar", *named, "--output", folder)
        self.assertEqual(sorted(p.name for p in folder.glob("*.pdf")), ["brief.ar.pdf", "brief.en.pdf", "report.ar.pdf", "report.en.pdf"])
        self.assertEqual(sorted(result["result"]["manifest"]["files"]), ["brief.ar.pdf", "brief.en.pdf", "report.ar.pdf", "report.en.pdf"])
        for path in folder.glob("*.pdf"):
            papers.Paper(path.read_bytes())
        self.cli("report", config, "--format", "json", *named, "--output", folder, code=2)
        self.assertIn("a font is only used with --format pdf", self.stderr)
        self.cli("report", config, "--format", "pdf", "--font", self.base / "none.ttf", "--output", folder, code=2)
        self.assertIn("none.ttf cannot be read", self.stderr)
        self.cli("report", config, "--format", "pdf", "--font", config, "--output", folder, code=2)
        self.assertIn("is no TrueType font", self.stderr)
        self.assertNotIn(str(self.base), self.stderr)


if __name__ == "__main__":
    with redirect_stderr(io.StringIO()):
        unittest.main()
