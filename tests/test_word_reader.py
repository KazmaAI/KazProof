"""Word files: what a person sees in Word is what the transcript says, with the paragraph that holds it."""
from __future__ import annotations

from pathlib import Path
import random
import sys
import time
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests")]

from kazproof.extract import numbering, office, word
from kazproof.extract.structured import Malformed
from kazproof.extract.transcript import TooMuch, Transcript
from kazproof.extract.word import read_word
from support.office import HEADINGS, NORMAL, cell, docx, level, listed, misplaced, num, pack, par, problems, row, run, shape, shown, strict, style, table, unpack

HIDE = "<w:vanish/>"
MONO = '<w:rFonts w:ascii="Consolas" w:hAnsi="Consolas"/>'
NESTED = shape(0, *(level(d, "".join(f"%{n + 1}." for n in range(d + 1))) for d in range(4)))
BULLETS = shape(1, *(level(d, "\u2022", "bullet") for d in range(4)))
LISTS = {"numbering": NESTED + BULLETS + num(1, 0) + num(2, 1) + num(3, 0, '<w:lvlOverride w:ilvl="0"><w:startOverride w:val="1"/></w:lvlOverride>'), "styles": HEADINGS}
ARABIC = "\u062d\u062f \u0627\u0644\u0637\u0644\u0628\u0627\u062a 500 \u0641\u064a \u0627\u0644\u062f\u0642\u064a\u0642\u0629."


def item(text, num=1, depth=0, **more):
    return par(text, props=listed(num, depth), **more)


def field(instruction, *result, begin=""):
    char = lambda kind, inside="": f'<w:r><w:fldChar w:fldCharType="{kind}">{inside}</w:fldChar></w:r>'  # noqa: E731
    return char("begin", begin) + f"<w:r><w:instrText>{instruction}</w:instrText></w:r>" + (char("separate") + "".join(result) if result else "") + char("end")


def drawing(inside, about='descr="A red valve"', kind="picture", uri=""):
    return (f'<w:r><w:drawing><wp:inline><wp:extent cx="1" cy="1"/><wp:docPr id="1" name="Thing 1" {about}><a:extLst/></wp:docPr><a:graphic><a:graphicData uri="{uri}">{inside}</a:graphicData></a:graphic></wp:inline></w:drawing></w:r>')


PIC = '<pic:pic><pic:nvPicPr><pic:cNvPr id="0" name="x.png"/></pic:nvPicPr></pic:pic>'


def boxed(*content):
    """A text box in both versions that Word writes."""
    inside = f"<w:txbxContent>{''.join(content)}</w:txbxContent>"
    new = drawing(f"<wps:wsp><wps:txbx>{inside}</wps:txbx></wps:wsp>", "").removeprefix("<w:r>").removesuffix("</w:r>")
    return f'<w:r><mc:AlternateContent><mc:Choice Requires="wps">{new}</mc:Choice><mc:Fallback><w:pict><v:shape><v:textbox>{inside}</v:textbox></v:shape></w:pict></mc:Fallback></mc:AlternateContent></w:r>'


class WordCase(unittest.TestCase):
    maxDiff = None

    def read(self, body, astray=(), **parts):
        """Read a document and follow every place that the reader names."""
        self.data = docx(body, **parts)
        found = read_word(self.data)
        self.assertEqual([x for x in misplaced(self.data, found) if not any(y in x for y in astray)], [])
        self.assertEqual(Transcript.decode(found.encode()), found)
        self.document = found.document()
        return found

    def labels(self, found):
        return [p.attrs.get("label") for p in found.parts]

    def told(self, found):
        return [detail for detail, _ in problems(found)]


class TextTests(WordCase):
    def test_paragraphs_keep_their_order_and_lead_to_their_place(self):
        found = self.read(par("One") + par() + par("Two ", run("three", "<w:b/>")) + par(ARABIC))
        self.assertEqual(shown(found), [("paragraph", "One"), ("paragraph", "Two three"), ("paragraph", ARABIC)])
        self.assertEqual([p.where for _, _, p in found.places], ["word/document.xml /body/p[1]", "word/document.xml /body/p[3]", "word/document.xml /body/p[4]"])
        self.assertEqual((found.problems, dict(found.left_out), found.unit, found.reader), ((), {}, "", "word"))

    def test_the_strict_kind_reads_the_same(self):
        body = par("Guide", style="Heading1") + item("One") + table(row("A", "B"), row("1", "2")) + par(drawing(PIC))
        data = docx(body, **LISTS)
        other = pack({name: strict(content.decode()) for name, content in unpack(data).items()})
        self.assertEqual(read_word(other).encode(), read_word(data).encode())
        self.assertIn(b"purl.oclc.org", unpack(other)["word/document.xml"])

    def test_white_space_and_signs_inside_a_paragraph(self):
        found = self.read(par("<w:r><w:t>A</w:t><w:br/><w:t>B</w:t><w:tab/><w:t>C</w:t><w:cr/><w:t>D</w:t><w:noBreakHyphen/><w:t>E co</w:t><w:softHyphen/><w:t>op</w:t><w:br w:type=\"page\"/><w:t>F</w:t></w:r>"), astray=["A B"])
        self.assertEqual(found.text, "A B C D-E coop F")

    def test_letters_of_fonts_with_signs_are_what_a_person_sees(self):
        """A tick is stored as another letter in the font Wingdings. A sign that is not known is told and never read as that letter."""
        sign = lambda char, font: f'<w:r><w:sym w:font="{font}" w:char="{char}"/></w:r>'  # noqa: E731
        found = self.read(par(sign("F0FC", "Wingdings"), " done") + par(run("\u00fc", '<w:rFonts w:ascii="Wingdings"/>'), " typed") + par("5 ", sign("F0B3", "Symbol"), " 3"), astray=["\u2713", "\u2265"])
        self.assertEqual(found.text.split("\n"), ["\u2713 done", "\u2713 typed", "5 \u2265 3"])
        found = self.read(par("Press ", sign("F0F1", "Wingdings 3")) + par("\ue123 x"), astray=["\ufffd"])
        self.assertEqual(found.text.split("\n"), ["Press \ufffd", "\ufffd x"])
        self.assertEqual(problems(found), [("a sign has no known letter", f"word/document.xml /body/p[{n}]") for n in (1, 2)])

    def test_raised_and_lowered_digits_are_not_joined_to_the_number_before(self):
        up, low = '<w:vertAlign w:val="superscript"/>', '<w:vertAlign w:val="subscript"/>'
        found = self.read(par("10", run("3", up), " files, H", run("2", low), "O, the 4", run("th", up), " of 10", run("-6", up)) + par("m", run("2", '<w:position w:val="8"/><w:sz w:val="16"/>'), " and 10", run("3", '<w:position w:val="2"/>')))
        self.assertEqual(found.text.split("\n"), ["10\u00b3 files, H\u2082O, the 4th of 10\u207b\u2076", "m\u00b2 and 103"])

    def test_text_inside_of_links_controls_and_tags_is_read(self):
        link = '<w:hyperlink r:id="rId7"><w:r><w:t>the page</w:t></w:r></w:hyperlink>'
        control = "<w:sdt><w:sdtPr><w:alias w:val=\"x\"/></w:sdtPr><w:sdtContent>{}</w:sdtContent></w:sdt>"
        found = self.read(par("See ", link, ", ", '<w:hyperlink w:anchor="a"><w:r><w:t>below</w:t></w:r></w:hyperlink>', " or ", control.format(run("this")), "<w:smartTag>" + run(" and that") + "</w:smartTag>") + control.format(par("A block") + table(row("A", "B"), row("1", "2"))),
                          links=[("rId7", "hyperlink", "https://example.org/", "External")])
        self.assertEqual([x for _, x in shown(found)], ["See the page, below or this and that", "A block", "A", "B", "1", "2"])
        self.assertEqual(found.places[1][2].where, "word/document.xml /body/sdt[1]/sdtContent/p[1]")
        self.assertEqual(dict(found.left_out), {"addresses of links": 1})

    def test_a_form_that_waits_for_text_holds_none(self):
        waiting = "<w:sdt><w:sdtPr><w:showingPlcHdr/></w:sdtPr><w:sdtContent>" + run("Click here to enter text.") + "</w:sdtContent></w:sdt>"
        found = self.read(par("Name: ", waiting) + par("Age: ", waiting.replace("<w:showingPlcHdr/>", '<w:showingPlcHdr w:val="0"/>').replace("Click here to enter text.", "40")))
        self.assertEqual((found.text, dict(found.left_out)), ("Name:\nAge: 40", {"empty fields of forms": 1}))

    def test_what_nobody_sees_is_counted_and_not_read(self):
        found = self.read(par("Seen ", run("secret", HIDE), run("old", "<w:strike/>"), run("older", "<w:dstrike/>"), run("back", '<w:vanish w:val="0"/>')) + par(run("All of it", HIDE)))
        self.assertEqual((found.text, dict(found.left_out)), ("Seen back", {"hidden texts": 2, "texts that are crossed out": 2}))

    def test_hidden_by_a_style_can_be_visible_again(self):
        """Word reads two styles that both hide as one that does not."""
        styles = NORMAL + style("Secret", "Secret", look=HIDE) + style("Ghost", "Ghost", look=HIDE, kind="character") + style("Child", "Child", based="Secret")
        ghost = '<w:rStyle w:val="Ghost"/>'
        found = self.read(par("a", style="Secret") + par("b", style="Child") + par("c", run("d", ghost)) + par(run("e", ghost), style="Secret") + par(run("f", '<w:vanish w:val="false"/>'), style="Secret"), styles=styles)
        self.assertEqual((found.text, found.left_out["hidden texts"]), ("c\ne\nf", 3))

    def test_tracked_changes_read_as_accepted_and_are_counted(self):
        who = 'w:id="1" w:author="Reader One"'
        body = (par("Keep ", f"<w:del {who}><w:r><w:delText>40</w:delText></w:r></w:del>", f"<w:ins {who}>{run('50')}</w:ins>", " days") + par(f"<w:moveFrom {who}>{run('moved')}</w:moveFrom>", props="<w:rPr><w:moveFrom/></w:rPr>") + par(f"<w:moveTo {who}>{run('moved')}</w:moveTo>")
                + par("The first half ", props="<w:rPr><w:del/></w:rPr>") + par("and the second"))
        found = self.read(body)
        self.assertEqual(found.text.split("\n"), ["Keep 50 days", "moved", "The first half and the second"])
        self.assertEqual(dict(found.left_out), {word.DELETED: 4, word.INSERTED: 2})
        self.assertEqual([p.where.rpartition("/")[2] for _, _, p in found.places], ["p[1]", "p[3]", "p[4]", "p[5]"])

    def test_a_large_first_letter_belongs_to_its_word(self):
        self.assertEqual(self.read(par("T", props='<w:framePr w:dropCap="drop"/>') + par("he server")).text, "The server")
        self.assertEqual(self.read(par("T", props='<w:framePr w:dropCap="none"/>') + par("he server")).text, "T\nhe server")

    def test_text_at_the_end_with_a_deleted_mark_is_not_lost(self):
        self.assertEqual(self.read(par("One") + par("Two", props="<w:rPr><w:del/></w:rPr>")).text, "One\nTwo")

    def test_the_reading_above_a_word_is_not_a_part_of_the_sentence(self):
        found = self.read(par("A ", "<w:r><w:ruby><w:rt>" + run("above") + "</w:rt><w:rubyBase>" + run("base") + "</w:rubyBase></w:ruby></w:r>"))
        self.assertEqual((found.text, dict(found.left_out)), ("A base", {"readings above words": 1}))

    def test_text_in_unknown_elements_is_told(self):
        found = self.read(par("A") + "<x9:new><w:p><w:r><w:t>lost</w:t></w:r></w:p></x9:new><x9:empty/>" + par("B", "<x9:odd><w:r><w:t>lost too</w:t></w:r></x9:odd>") + '<w:altChunk r:id="rId5"/>')
        self.assertEqual(found.text, "A\nB")
        self.assertEqual(problems(found), [("text in an element new is not read", "word/document.xml /body/new[1]"), ("text in an element odd is not read", "word/document.xml /body/p[2]"), ("a part in another format is not read", "word/document.xml /body/altChunk[1]")])


class HeadingTests(WordCase):
    def test_the_level_comes_from_the_paragraph_the_style_or_the_one_below_it(self):
        styles = HEADINGS + style("Mine", "Mine", based="Heading2") + style("Flat", "Flat", based="Heading2", props='<w:outlineLvl w:val="9"/>') + style("Bare", "heading 5") + style("Title", "Title") + style("Sub", "Subtitle")
        body = [("a", "Heading1", "", 1), ("b", "Mine", "", 2), ("c", "Flat", "", 0), ("d", "Bare", "", 5), ("e", "Title", "", 1), ("f", "Sub", "", 0), ("g", "", '<w:outlineLvl w:val="2"/>', 3), ("h", "Mine", '<w:outlineLvl w:val="9"/>', 0), ("i", "Heading1", '<w:outlineLvl w:val="9"/>', 1), ("j", "", "", 0)]
        found = self.read("".join(par(text, style=name, props=props) for text, name, props, _ in body), styles=styles)
        self.assertEqual([p.attrs.get("level", 0) for p in found.parts], [x[3] for x in body])

    def test_styles_with_names_in_other_languages_are_headings(self):
        names = ["\u00dcberschrift 2", "Titre 2", "T\u00edtulo 2", "\u0639\u0646\u0648\u0627\u0646 2", "\u0627\u0644\u0639\u0646\u0648\u0627\u0646 2", "Heading 2"]
        found = self.read("".join(par("x", style=f"S{n}") for n in range(len(names))) + par("y", style="Z"), styles=NORMAL + "".join(style(f"S{n}", name) for n, name in enumerate(names)) + style("Z", "Heading for 2"))
        self.assertEqual([p.attrs.get("level", 0) for p in found.parts], [2] * len(names) + [0])

    def test_headings_lead_to_what_stands_below_them(self):
        self.read(par("Guide", style="Heading1") + par("Limits", style="Heading2") + par("40 days") + par("Other", style="Heading1") + par("More"), styles=HEADINGS)
        self.assertEqual([b.heading for b in self.document.blocks if b.form == "paragraph"], [("Guide", "Limits"), ("Other",)])

    def test_a_style_that_does_not_exist_is_told_once(self):
        found = self.read(par("A", style="Heading1") + par("B", style="Heading1"), styles=NORMAL)
        self.assertEqual(shown(found), [("paragraph", "A"), ("paragraph", "B")])
        self.assertEqual(problems(found), [("a paragraph names a style that the file does not define", "word/document.xml /body/p[1]")])

    def test_styles_that_build_on_each_other_in_a_circle_come_to_an_end(self):
        found = self.read(par("A", style="X"), styles=style("X", "X", based="Y") + style("Y", "Y", based="X"))
        self.assertEqual(shown(found), [("paragraph", "A")])

    def test_a_heading_has_the_number_that_word_shows(self):
        found = self.read(par("Guide", style="Heading1", props=listed(1)) + par("Limits", style="Heading2", props=listed(1, 1)) + par("Other", style="Heading2", props=listed(1, 1)), **LISTS)
        self.assertEqual(([x for x, _ in shown(found)], self.labels(found)), (["heading"] * 3, ["1.", "1.1.", "1.2."]))

    def test_a_table_of_contents_is_not_a_statement(self):
        """The list of headings is marked as navigation, by its field, by its control or by its styles."""
        toc = '<w:r><w:fldChar w:fldCharType="begin"/></w:r><w:r><w:instrText> TOC \\o "1-3" </w:instrText></w:r><w:r><w:fldChar w:fldCharType="separate"/></w:r>'
        control = '<w:sdt><w:sdtPr><w:docPartObj><w:docPartGallery w:val="Table of Contents"/></w:docPartObj></w:sdtPr><w:sdtContent>' + par("Contents") + "</w:sdtContent></w:sdt>"
        found = self.read(par(toc, run("Setup 1")) + par("Limits 2") + par('<w:r><w:fldChar w:fldCharType="end"/></w:r>') + par("Text") + control + par("Deep 3", style="TOC2") + par("After"), styles=NORMAL + style("TOC2", "toc 2"))
        self.assertEqual([(found.text[p.start:p.end], p.attrs.get("area")) for p in found.parts], [("Setup 1", "navigation"), ("Limits 2", "navigation"), ("Text", None), ("Contents", "navigation"), ("Deep 3", "navigation"), ("After", None)])


class ListTests(WordCase):
    def test_entries_have_the_numbers_that_word_shows(self):
        body = item("a") + item("b", depth=1) + item("c", depth=1) + item("d") + item("e", depth=1) + item("f", depth=2)
        found = self.read(body, **LISTS)
        self.assertEqual(self.labels(found), ["1.", "1.1.", "1.2.", "2.", "2.1.", "2.1.1."])
        self.assertEqual([(p.attrs["depth"], p.attrs["ordinal"]) for p in found.parts], [(1, 1), (2, 1), (2, 2), (1, 2), (2, 1), (3, 1)])
        items = [p.attrs["item"] for p in found.parts]
        self.assertEqual([p.attrs.get("within") for p in found.parts], [None, items[0], items[0], None, items[3], items[4]])
        self.assertEqual([p.attrs["list"] for p in found.parts], [1, 2, 2, 1, 3, 4])

    def test_a_list_goes_on_after_other_text_and_another_number_starts_it_again(self):
        found = self.read(item("a") + par("Between") + item("b") + item("c", 3) + item("d", 3) + item("e"), **LISTS)
        self.assertEqual(self.labels(found), ["1.", None, "2.", "1.", "2.", "3."])
        self.assertEqual([p.attrs.get("list") for p in found.parts], [1, None, 1, 2, 2, 2])

    def test_bullets_have_no_number(self):
        found = self.read(item("a", 2) + item("b", 2, 1) + item("c", 0), **LISTS)
        self.assertEqual([(form, p.attrs.get("ordered"), p.attrs.get("ordinal")) for (form, _), p in zip(shown(found), found.parts)], [("list_item", False, None)] * 2 + [("paragraph", None, None)])

    def test_a_style_can_bring_its_list_and_its_level(self):
        """Checked with Word: a paragraph that only names another list keeps the level of its style."""
        linked = shape(0, *(f'<w:lvl w:ilvl="{d}"><w:start w:val="1"/><w:numFmt w:val="decimal"/><w:pStyle w:val="L{d}"/><w:lvlText w:val="{".".join(f"%{n + 1}" for n in range(d + 1))}"/></w:lvl>' for d in range(3)))
        other = shape(1, *(level(d, f"({'.'.join(f'%{n + 1}' for n in range(d + 1))})") for d in range(3)))
        props = '<w:numPr><w:numId w:val="1"/></w:numPr>'
        styles = NORMAL + style("L0", "L0", props=props) + style("L1", "L1", props=props) + style("Own", "Own", props='<w:numPr><w:ilvl w:val="2"/><w:numId w:val="1"/></w:numPr>') + style("Child", "Child", based="L1")
        body = [par("a", style="L0"), par("b", style="L1"), par("c", style="Child"), par("d", style="Own"), par("e", style="L0", props='<w:numPr><w:ilvl w:val="1"/></w:numPr>'), par("f", style="L0", props='<w:numPr><w:numId w:val="0"/></w:numPr>'), par("g", style="L1", props='<w:numPr><w:numId w:val="2"/></w:numPr>')]
        self.assertEqual(self.labels(self.read("".join(body), styles=styles, numbering=linked + other + num(1, 0) + num(2, 1))), ["1", "1.1", "1.2", "1.2.1", "1.3", None, "(1.1)"])

    def test_hidden_paragraphs_count_and_deleted_ones_do_not(self):
        hidden, gone = item(run("b", HIDE)), par("<w:del><w:r><w:delText>c</w:delText></w:r></w:del>", props=listed(1) + "<w:rPr><w:del/></w:rPr>")
        self.assertEqual(self.labels(self.read(item("a") + hidden + item("d"), **LISTS)), ["1.", "3."])
        self.assertEqual(self.labels(self.read(item("a") + gone + item("d"), **LISTS)), ["1.", "2."])
        self.assertEqual(self.labels(self.read(item("a") + par(props=listed(1)) + item("d"), **LISTS)), ["1.", "3."])

    def test_notes_and_text_boxes_count_for_themselves(self):
        body = item("one") + par("x", boxed(item("box a"))) + par("y", '<w:r><w:footnoteReference w:id="2"/></w:r>') + par("z", boxed(item("box b"))) + item("two")
        found = self.read(body, footnotes=f'<w:footnote w:id="2">{item("note")}</w:footnote>', **LISTS)
        self.assertEqual({found.text[p.start:p.end]: p.attrs["label"] for p in found.parts if "label" in p.attrs}, {"one": "1.", "box a": "1.", "note": "1.", "box b": "2.", "two": "2."})
        self.assertEqual([p.attrs["list"] for p in found.parts if p.form == "list_item"], [1, 2, 2, 1])

    def test_a_number_that_is_not_certain_is_told(self):
        """An unknown form of numbers, and a level that goes on forever but was left out."""
        found = self.read(item("a") + item("b"), numbering=shape(0, level(0, "%1", "hebrew1")) + num(1, 0), styles=NORMAL)
        self.assertEqual((self.told(found), self.labels(found)), (["the number in front of a paragraph has a form that is not known here"] * 2, [None, None]))
        stubborn = shape(0, level(0, "%1."), level(1, "%1.%2.", more='<w:lvlRestart w:val="0"/>'), level(2, "%1.%2.%3.")) + num(1, 0)
        found = self.read(item("a") + item("b", depth=1) + item("c") + item("d", depth=2), numbering=stubborn, styles=NORMAL)
        self.assertEqual((self.told(found), self.labels(found)), (["the number in front of a paragraph is not certain"], ["1.", "1.1.", "2.", None]))

    def test_a_list_that_the_file_does_not_define_shows_nothing(self):
        self.assertEqual(shown(self.read(item("a", 9), **LISTS)), [("paragraph", "a")])
        self.assertEqual(shown(self.read(item("a"), numbering=shape(0, level(0, "", "none")) + num(1, 0), styles=NORMAL)), [("paragraph", "a")])


class NumberTests(unittest.TestCase):
    """What Word shows was asked from Word itself, for thousands of numbers in invented documents."""

    def count(self, shapes, steps):
        parts = docx("", numbering=shapes)
        lists = numbering.Numbering(office.Package(parts).tree("word/numbering.xml", "w:numbering"), {"Mine": "7"})
        return [mark.label if (mark := lists.count(str(num), depth)) else None for num, depth in steps]

    def test_forms_of_numbers(self):
        for number, form, expected in ((4, "decimal", "4"), (4, "decimalZero", "04"), (12, "decimalZero", "12"), (1994, "upperRoman", "MCMXCIV"), (4, "lowerRoman", "iv"), (26, "upperLetter", "Z"), (27, "lowerLetter", "aa"), (53, "lowerLetter", "aaa"),
                                       (797, "lowerLetter", "q"), (2, "arabicAlpha", "\u0628"), (3, "arabicAbjad", "\u062c"), (1, "ordinal", "1st"), (12, "ordinal", "12th"), (22, "ordinal", "22nd"), (111, "ordinal", "111th"), (21, "cardinalText", "Twenty-one"),
                                       (40, "ordinalText", "Fortieth"), (12, "ordinalText", "Twelfth"), (3991, "cardinalText", "Three thousand nine hundred ninety-one"), (0, "upperRoman", ""), (0, "lowerLetter", ""), (0, "decimal", "0"), (5, "none", ""), (5, "chicago", None)):
            self.assertEqual(numbering.written(number, form), expected, (number, form))

    def test_a_higher_level_starts_the_lower_ones_again(self):
        self.assertEqual(self.count(NESTED + num(1, 0), [(1, 0), (1, 1), (1, 1), (1, 0), (1, 1), (1, 2), (1, 1), (1, 2)]), ["1.", "1.1.", "1.2.", "2.", "2.1.", "2.1.1.", "2.2.", "2.2.1."])

    def test_a_level_can_wait_for_a_higher_one_than_the_next(self):
        shapes = shape(0, level(0, "%1."), level(1, "%1.%2."), level(2, "%3)", more='<w:lvlRestart w:val="1"/>')) + num(1, 0)
        self.assertEqual(self.count(shapes, [(1, 0), (1, 1), (1, 2), (1, 1), (1, 2), (1, 0), (1, 1), (1, 2)]), ["1.", "1.1.", "1)", "1.2.", "2)", "2.", "2.1.", "1)"])
        self.assertEqual(self.count(shapes.replace('lvlRestart w:val="1"', 'lvlRestart w:val="0"'), [(1, 0), (1, 1), (1, 2), (1, 0), (1, 1), (1, 2)])[-1], "2)")

    def test_a_level_that_is_left_out_counts_as_used(self):
        self.assertEqual(self.count(NESTED + num(1, 0), [(1, 1), (1, 0), (1, 2), (1, 1)]), ["1.1.", "2.", "2.1.1.", "2.2."])

    def test_two_numbers_of_one_list_go_on_and_an_own_start_counts_once(self):
        start = '<w:lvlOverride w:ilvl="0"><w:startOverride w:val="5"/></w:lvlOverride>'
        self.assertEqual(self.count(NESTED + num(1, 0) + num(2, 0) + num(3, 0, start), [(1, 0), (2, 0), (3, 0), (3, 0), (1, 0), (3, 0)]), ["1.", "2.", "5.", "6.", "7.", "8."])

    def test_an_own_level_changes_the_look_and_only_with_an_own_start_the_number(self):
        own = level(0, "<%1>", "upperRoman", 7)
        look, both = f'<w:lvlOverride w:ilvl="0">{own}</w:lvlOverride>', f'<w:lvlOverride w:ilvl="0"><w:startOverride w:val="1"/>{own}</w:lvlOverride>'
        self.assertEqual(self.count(NESTED + num(1, 0) + num(2, 0, look) + num(3, 0, both), [(1, 0), (2, 0), (3, 0), (1, 0)]), ["1.", "<II>", "<VII>", "8."])

    def test_legal_numbers_are_digits_in_every_level(self):
        shapes = shape(0, level(0, "%1", "upperRoman"), level(1, "%1.%2", "lowerLetter", more="<w:isLgl/>"), level(2, "%1.%2.%3")) + num(1, 0)
        self.assertEqual(self.count(shapes, [(1, 0), (1, 1), (1, 2)]), ["I", "1.1", "I.a.1"])

    def test_a_list_of_a_style_is_found_through_its_number(self):
        shapes = shape(0, more='<w:numStyleLink w:val="Mine"/>') + shape(1, level(0, "%1)", start=3)) + num(1, 0) + num(7, 1)
        self.assertEqual(self.count(shapes, [(1, 0), (7, 0)]), ["3)", "4)"])
        self.assertEqual(self.count(shape(0, more='<w:numStyleLink w:val="Mine"/>') + num(1, 0) + num(7, 0), [(1, 0)]), [None])

    def test_a_missing_start_is_zero_and_hidden_numbers_are_empty(self):
        self.assertEqual(self.count(shape(0, level(0, "%1", start=None), level(1, "%2", more="").replace("<w:lvlText", "<w:rPr><w:vanish/></w:rPr><w:lvlText")) + num(1, 0), [(1, 0), (1, 1)]), ["0", ""])


class TableTests(WordCase):
    def cells(self, found, table=1):
        return [(p.attrs["row"], p.attrs["column"], found.text[p.start:p.end], p.attrs["header"], p.attrs["column_name"], p.attrs["row_name"]) for p in found.parts if p.form == "cell" and p.attrs["table"] == table]

    def test_the_first_row_names_the_columns(self):
        found = self.read(table(row("Name", "Value"), row("Port", "8080")))
        self.assertEqual(self.cells(found), [(0, 0, "Name", True, "Name", ""), (0, 1, "Value", True, "Value", ""), (1, 0, "Port", False, "Name", "Port"), (1, 1, "8080", False, "Value", "Port")])
        self.assertEqual(found.places[3][2].where, "word/document.xml /body/tbl[1]/tr[2]/tc[2]/p[1]")

    def test_rows_that_repeat_on_every_page_are_the_header(self):
        head = "<w:tblHeader/>"
        found = self.read(table(row("Plan", "Limits", props=head), row("", "Days", props=head), row("Basic", "40")))
        self.assertEqual([x[3:5] for x in self.cells(found)][-2:], [(False, "Plan"), (False, "Limits \u203a Days")])
        self.assertEqual([x[3] for x in self.cells(self.read(table(row("A", "B", props=head), row("C", "D", props=head))))], [True, True, False, False])

    def test_a_table_can_say_that_its_first_row_is_no_header(self):
        rows = row("Port", "8080"), row("Host", "local")
        for look, expected in (('<w:tblLook w:firstRow="0"/>', False), ('<w:tblLook w:val="0400"/>', False), ('<w:tblLook w:val="04A0"/>', True), ("", True)):
            self.assertEqual(self.cells(self.read(table(*rows, props=look)))[1][3], expected, look)
        bold = row(cell(par(run("Name", "<w:b/>"))), cell(par(run("Value", "<w:b/>"))))
        self.assertTrue(self.cells(self.read(table(bold, *rows, props='<w:tblLook w:firstRow="0"/>')))[1][3])

    def test_merged_cells_reach_over_columns_and_rows(self):
        wide, top, on = '<w:gridSpan w:val="2"/>', '<w:vMerge w:val="restart"/>', "<w:vMerge/>"
        found = self.read(table(row("Name", "Low", "High"), row(cell("Cache", props=top), "1", "2"), row(cell(par(), props=on), "3", "4"), row("All", cell("5", props=wide))))
        self.assertEqual([x[2:] for x in self.cells(found)][3:], [("Cache", False, "Name", "Cache"), ("1", False, "Low", "Cache"), ("2", False, "High", "Cache"), ("3", False, "Low", "Cache"), ("4", False, "High", "Cache"), ("All", False, "Name", "All"), ("5", False, "Low", "All")])
        self.assertEqual(self.told(found), ["1 merged cell in table 1 is named by the first row and column only"])

    def test_text_below_a_merged_cell_is_counted(self):
        found = self.read(table(row("A", "B"), row(cell("C", props='<w:vMerge w:val="restart"/>'), "1"), row(cell("lost", props="<w:vMerge/>"), "2")))
        self.assertEqual(dict(found.left_out), {"texts in cells that a merged cell covers": 1})
        self.assertNotIn("lost", found.text)

    def test_a_merged_cell_without_a_beginning_is_a_cell(self):
        self.assertEqual([x[2] for x in self.cells(self.read(table(row("A", "B"), row(cell("C", props="<w:vMerge/>"), "1"))))], ["A", "B", "C", "1"])

    def test_columns_are_the_places_where_cells_begin(self):
        """Rows can leave out cells at the start, and cells can be wider than the ones above."""
        found = self.read(table(row(cell("A", props='<w:gridSpan w:val="3"/>'), "B"), row("1", cell("2", props='<w:gridSpan w:val="2"/>'), "3"), row("4", "5", props='<w:gridBefore w:val="1"/>')))
        self.assertEqual([(x[0], x[1], x[2], x[4]) for x in self.cells(found)], [(0, 0, "A", "A"), (0, 3, "B", "B"), (1, 0, "1", "A"), (1, 1, "2", "A"), (1, 3, "3", "B"), (2, 1, "4", "A"), (2, 2, "5", "A")])

    def test_a_cell_joins_its_paragraphs_and_counts_its_numbers(self):
        found = self.read(table(row("A", "B"), row(cell(item("One"), item("Two")), cell(par("Head", style="Heading1"), "text"))), **LISTS)
        self.assertEqual([x[2] for x in self.cells(found)][2:], ["One Two", "Head text"])
        self.assertEqual((dict(found.left_out), {p.form for p in found.parts}), ({"numbers of lists in tables": 2}, {"cell"}))
        self.assertEqual(self.labels(self.read(table(row("A", "B"), row(cell(item("One")), "x")) + item("Two"), **LISTS))[-1], "2.")

    def test_a_table_inside_of_a_cell_follows_as_its_own(self):
        found = self.read(table(row("A", "B"), row("C", cell("D", table(row("E", "F"), row("1", "2")), par()))) + par("After"))
        self.assertEqual([[x[2] for x in self.cells(found, n)] for n in (1, 2)], [["A", "B", "C", "D"], ["E", "F", "1", "2"]])
        self.assertEqual(shown(found)[-1], ("paragraph", "After"))
        self.assertIn("/tc[2]/tbl[1]/tr[1]/tc[1]/p[1]", found.places[4][2].where)

    def test_a_frame_with_one_column_is_text(self):
        found = self.read(table(row(cell(par("Note", style="Heading2"), "Keep it dry."))) + table(row("One"), row("Two")), styles=HEADINGS)
        self.assertEqual(shown(found), [("heading", "Note"), ("paragraph", "Keep it dry."), ("paragraph", "One"), ("paragraph", "Two")])

    def test_one_row_has_no_header(self):
        self.assertEqual([x[3:] for x in self.cells(self.read(table(row("Port", "8080"))))], [(False, "", "Port"), (False, "", "Port")])

    def test_hidden_and_deleted_rows_are_left_out(self):
        found = self.read(table(row("A", "B"), row("1", "2", props="<w:hidden/>"), row("3", "4", props="<w:del/>"), row("5", "6", props="<w:ins/>")))
        self.assertEqual([x[2] for x in self.cells(found)], ["A", "B", "5", "6"])
        self.assertEqual(dict(found.left_out), {"hidden rows of tables": 1, word.DELETED: 1, word.INSERTED: 1})

    def test_cells_in_controls_are_cells(self):
        control = lambda x: f"<w:sdt><w:sdtContent>{x}</w:sdtContent></w:sdt>"  # noqa: E731
        found = self.read(table(row("A", "B"), control(row("1", control(cell("2"))))))
        self.assertEqual([x[2] for x in self.cells(found)], ["A", "B", "1", "2"])

    def test_captions_name_their_table(self):
        styles = NORMAL + style("Caption", "caption") + style("Table", "Table", based="Caption")
        rows = table(row("A", "B"), row("1", "2"))
        cap = lambda text: par(text, style="Table")  # noqa: E731
        expect = lambda found: [(found.text[p.start:p.end], p.attrs.get("table")) for p in found.parts if p.form == "caption"]  # noqa: E731
        self.assertEqual(expect(self.read(cap("Table 1") + par() + rows + cap("Table 2") + rows, styles=styles)), [("Table 1", 1), ("Table 2", 2)])
        self.assertEqual(expect(self.read(rows + cap("Table 1") + par("x"), styles=styles)), [("Table 1", 1)])
        self.assertEqual(expect(self.read(par("x") + cap("Table 1") + par("x") + rows, styles=styles)), [("Table 1", None)])
        self.assertEqual(expect(self.read(par(drawing(PIC)) + cap("The valve") + rows, styles=styles)), [("The valve", None)])
        self.assertEqual(expect(self.read(cap("Figure 3 The valve") + rows + cap("\u0634\u0643\u0644 4") + par("x"), styles=styles)), [("Figure 3 The valve", None), ("\u0634\u0643\u0644 4", None)])


class CodeTests(WordCase):
    def test_words_in_a_font_for_code_are_code(self):
        found = self.read(par("Run ", run("npm start", MONO), " now, ", run("not this", '<w:rFonts w:ascii="Calibri"/>')))
        part, = found.parts
        self.assertEqual((part.form, [found.text[a:b] for a, b in part.codes]), ("paragraph", ["npm start"]))

    def test_paragraphs_of_code_become_one_block_with_its_lines(self):
        styles = NORMAL + style("Code", "HTML Preformatted")
        found = self.read(par(run("for x in y:", MONO)) + par(run("    go(x)", MONO)) + par("Text") + par("a", style="Code") + par(style="Code") + par("  b", style="Code") + par(run("Seen", MONO), "."), styles=styles)
        self.assertEqual(shown(found), [("code", "for x in y:\n    go(x)"), ("paragraph", "Text"), ("code", "a\n\n  b"), ("paragraph", "Seen.")])

    def test_a_style_for_letters_can_mark_code(self):
        styles = NORMAL + style("SourceText", "Source Text", kind="character") + style("Zip", "Postcode", kind="character")
        found = self.read(par("Call ", run("run()", '<w:rStyle w:val="SourceText"/>'), " in ", run("90210", '<w:rStyle w:val="Zip"/>')), styles=styles)
        self.assertEqual([found.text[a:b] for a, b in found.parts[0].codes], ["run()"])

    def test_a_document_in_such_a_font_is_not_code(self):
        look = f"<w:docDefaults><w:rPrDefault><w:rPr>{MONO}</w:rPr></w:rPrDefault></w:docDefaults>"
        self.assertEqual(shown(self.read(par("Plain words"), styles=look + NORMAL)), [("paragraph", "Plain words")])
        self.assertEqual(shown(self.read(par("Plain words"), styles=style("Normal", "Normal", default=True, look=MONO))), [("paragraph", "Plain words")])

    def test_arabic_letters_have_a_font_of_their_own(self):
        look = '<w:rFonts w:ascii="Consolas" w:cs="Arial"/>'
        self.assertEqual(shown(self.read(par(run("\u0645\u0631\u062d\u0628\u0627", look)))), [("paragraph", "\u0645\u0631\u062d\u0628\u0627")])
        self.assertEqual(shown(self.read(par(run("abc", look + "<w:rtl/>")))), [("paragraph", "abc")])
        self.assertEqual(shown(self.read(par(run("abc", look)))), [("code", "abc")])

    def test_an_entry_of_a_list_stays_one(self):
        found = self.read(item(run("npm start", MONO)), **LISTS)
        self.assertEqual((found.parts[0].form, found.parts[0].codes), ("list_item", ((0, 9),)))


class FieldTests(WordCase):
    def test_the_result_is_read_and_the_instruction_is_not(self):
        found = self.read(par("See page ", field(" PAGEREF x ", run("12")), " and ", '<w:fldSimple w:instr=" REF y ">' + run("section 3") + "</w:fldSimple>"))
        self.assertEqual((found.text, self.told(found)), ("See page 12 and section 3", []))

    def test_a_field_inside_of_an_instruction_is_not_shown(self):
        begin, middle, end = ('<w:r><w:fldChar w:fldCharType="%s"/></w:r>' % x for x in ("begin", "separate", "end"))
        inner = field(" MERGEFIELD Name ", run("Hidden"))
        found = self.read(par("A ", begin, "<w:r><w:instrText> IF </w:instrText></w:r>", inner, "<w:r><w:instrText> = 1 </w:instrText></w:r>", middle, run("shown"), end, " B"))
        self.assertEqual(found.text, "A shown B")

    def test_a_field_can_reach_over_paragraphs(self):
        begin, middle, end = ('<w:r><w:fldChar w:fldCharType="%s"/></w:r>' % x for x in ("begin", "separate", "end"))
        found = self.read(par(begin, "<w:r><w:instrText> INCLUDETEXT x </w:instrText></w:r>") + par(run("not yet"), middle, run("One")) + par("Two") + par(end, "Three"))
        self.assertEqual(found.text, "One\nTwo\nThree")

    def test_a_date_of_today_is_not_a_part_of_the_document(self):
        found = self.read(par("Printed ", field(" DATE \\@ x ", run("5 May 2026")), " by hand") + par('<w:fldSimple w:instr="TIME">' + run("10:00") + "</w:fldSimple>", field(" CREATEDATE ", run("1 May 2026"))))
        self.assertEqual(found.text, "Printed by hand\n1 May 2026")
        self.assertEqual(problems(found), [("a date that a program fills in anew each time is not read", f"word/document.xml /body/p[{n}]") for n in (1, 2)])

    def test_a_field_without_a_result_is_told_if_word_shows_something(self):
        found = self.read(par("A", field(' XE "word" ')) + par("B", field(" SYMBOL 183 ")))
        self.assertEqual(problems(found), [("a field has no stored result", "word/document.xml /body/p[2]")])

    def test_boxes_and_choices_of_forms(self):
        box = lambda inside: field(" FORMCHECKBOX ", begin=f"<w:ffData><w:checkBox>{inside}</w:checkBox></w:ffData>")  # noqa: E731
        choice = lambda inside: field(" FORMDROPDOWN ", begin=f'<w:ffData><w:ddList>{inside}<w:listEntry w:val="Red"/><w:listEntry w:val="Blue"/></w:ddList></w:ffData>')  # noqa: E731
        body = par(box("<w:checked/>"), " a ", box('<w:default w:val="1"/><w:checked w:val="0"/>'), " b ", box('<w:default w:val="1"/>'), " c") + par("x ", choice('<w:result w:val="1"/>'), " ", choice(""), " ", choice('<w:result w:val="9"/>'))
        self.assertEqual(self.read(body, astray=["\u2612", "Blue"]).text, "\u2612 a \u2610 b \u2612 c\nx Blue Red")

    def test_a_field_without_an_end_does_not_swallow_the_rest(self):
        broken = '<w:r><w:fldChar w:fldCharType="begin"/></w:r><w:r><w:instrText> REF x </w:instrText></w:r>'
        found = self.read(par("A ", broken) + par("B ", field(" REF y ", run("c"))) + par("D"))
        self.assertEqual((found.text, self.told(found)), ("A\nB c\nD", ["a field has no beginning or no end"]))
        found = self.read(par("A") + par("D", '<w:r><w:fldChar w:fldCharType="end"/></w:r>') + par("E ", field(" REF y ", run("c"))))
        self.assertEqual((found.text, self.told(found)), ("A\nD\nE c", ["a field has no beginning or no end"]))

    def test_addresses_are_counted(self):
        found = self.read(par(field(' HYPERLINK "https://example.org" ', run("the page"))))
        self.assertEqual((found.text, dict(found.left_out)), ("the page", {"addresses of links": 1}))


class NoteTests(WordCase):
    def ref(self, number, kind="footnote"):
        return f'<w:r><w:{kind}Reference w:id="{number}"/></w:r>'

    def test_a_note_follows_the_paragraph_that_mentions_it(self):
        notes = f'<w:footnote w:id="0" w:type="separator">{par("line")}</w:footnote><w:footnote w:id="1">{par("Unused")}</w:footnote><w:footnote w:id="2">{par("<w:r><w:footnoteRef/></w:r>", " Only on ", run("Mondays", MONO), ".")}{par("Or never.")}</w:footnote>'
        found = self.read(par("Keep 40 days", self.ref(2), ".") + par("Again", self.ref(2)) + par("End", self.ref(5, "endnote")), footnotes=notes, endnotes=f'<w:endnote w:id="5">{par("Last")}</w:endnote>')
        self.assertEqual(shown(found), [("paragraph", "Keep 40 days."), ("footnote", "Only on Mondays."), ("footnote", "Or never."), ("paragraph", "Again"), ("paragraph", "End"), ("footnote", "Last")])
        self.assertEqual([p.where for _, _, p in found.places][1:3], ["word/footnotes.xml /footnotes/footnote[3]/p[1]", "word/footnotes.xml /footnotes/footnote[3]/p[2]"])
        self.assertEqual((dict(found.left_out), found.problems), ({"notes that no text mentions": 1}, ()))

    def test_a_note_that_is_missing_is_told(self):
        found = self.read(par("A", self.ref(8)))
        self.assertEqual(problems(found), [("the text of a footnote is missing", "word/document.xml /body/p[1]")])

    def test_a_note_in_a_table_follows_the_table(self):
        found = self.read(table(row("A", "B"), row("C", cell(par("D", self.ref(2))))) + par("E"), footnotes=f'<w:footnote w:id="2">{par("Note")}</w:footnote>')
        self.assertEqual([x for _, x in shown(found)], ["A", "B", "C", "D", "Note", "E"])

    def test_a_note_that_mentions_itself_comes_to_an_end(self):
        found = self.read(par("A", self.ref(2)), footnotes=f'<w:footnote w:id="2">{par("Note", self.ref(2))}</w:footnote>')
        self.assertEqual((found.text, self.told(found)), ("A\nNote", []))

    def test_comments_headers_and_macros_are_counted(self):
        found = self.read(par("A", '<w:commentRangeStart w:id="0"/>', '<w:r><w:commentReference w:id="0"/></w:r>'), comments=f'<w:comment w:id="0">{par("Why?")}</w:comment><w:comment w:id="1">{par("So")}</w:comment>', header1=par("Secret"), footer1=par(), footer2=par(field(" PAGE ")),
                          extra={"word/vbaProject.bin": b"\x00"}, main="application/vnd.ms-word.document.macroEnabled.main+xml")
        self.assertEqual((found.text, dict(found.left_out)), ("A", {"comments": 2, "headers and footers": 2, "macros": 1}))


class PictureTests(WordCase):
    def test_an_alternative_text_is_read_with_its_attribute(self):
        found = self.read(par("Open ", drawing(PIC), " it.") + par(drawing(PIC, 'title="Only a title"')))
        self.assertEqual(shown(found), [("paragraph", "Open it."), ("alt", "A red valve"), ("alt", "Only a title")])
        self.assertEqual(found.places[1][2].where, "word/document.xml /body/p[1]/r[2]/drawing[1]/inline[1]/docPr[1]/@descr")
        self.assertEqual(dict(found.left_out), {})

    def test_other_pictures_are_counted(self):
        adorn = '<a:extLst><a:ext uri="x"><adec:decorative val="1"/></a:ext></a:extLst>'
        found = self.read(par("A", drawing(PIC, ""), drawing(PIC, "").replace("<a:extLst/>", adorn), drawing(PIC, 'descr="x" hidden="1"')))
        self.assertEqual((found.text, dict(found.left_out)), ("A", {"pictures without an alternative text": 1, "pictures that only decorate": 1, "hidden pictures and shapes": 1}))

    def test_a_document_of_pictures_is_told(self):
        self.assertEqual(self.told(self.read(par(drawing(PIC, "")))), ["the document holds only pictures"])
        self.assertEqual(self.told(self.read(par())), [])

    def test_charts_and_formulas_are_told_with_their_place(self):
        chart = drawing('<c:chart r:id="rId9"/>')
        curved = "<m:oMath><m:f><m:num><m:r><m:t>1</m:t></m:r></m:num><m:den><m:r><m:t>2</m:t></m:r></m:den></m:f></m:oMath>"
        found = self.read(par("Sales", chart) + par("It is ", curved, " or ", "<m:oMath><m:r><m:t>a=b+1</m:t></m:r></m:oMath>", ".") + par(f"<m:oMathPara>{curved}</m:oMathPara>"), astray=["\ufffc"])
        self.assertEqual(shown(found), [("paragraph", "Sales"), ("alt", "A red valve"), ("paragraph", "It is \ufffc or a=b+1."), ("paragraph", "\ufffc")])
        self.assertEqual(problems(found), [("a chart is not read", "word/document.xml /body/p[1]/r[2]/drawing[1]/inline[1]/graphic/graphicData/chart[1]"), ("a formula is not read", "word/document.xml /body/p[2]/oMath[1]"), ("a formula is not read", "word/document.xml /body/p[3]/oMathPara[1]/oMath[1]")])

    def test_a_text_box_is_read_once(self):
        """The file holds it twice, for new and for old programs."""
        found = self.read(par("Before ", boxed(par("In the box"), par("Big", style="Heading1")), "after") + par("Next"), styles=HEADINGS)
        self.assertEqual(shown(found), [("paragraph", "Before after"), ("paragraph", "In the box"), ("paragraph", "Big"), ("paragraph", "Next")])
        self.assertIn("/AlternateContent[1]/Choice[1]/drawing[1]/inline[1]/graphic/graphicData/wsp[1]/txbx[1]/txbxContent/p[1]", found.places[1][2].where)
        new = boxed(par("In the box"))
        self.assertIn("/Fallback[1]/pict[1]/shape[1]/textbox[1]/txbxContent/p[1]", self.read(par("A", new.replace('Requires="wps"', 'Requires="x9"'))).places[1][2].where)

    def test_shapes_in_groups_are_read(self):
        group = '<x:wgp xmlns:x="http://schemas.microsoft.com/office/word/2010/wordprocessingGroup"><x:grpSpPr/><wps:wsp><wps:cNvPr id="3" name="a"/><wps:txbx><w:txbxContent>' + par("Inside") + '</w:txbxContent></wps:txbx></wps:wsp><pic:pic><pic:nvPicPr><pic:cNvPr id="4" name="b" descr="A pump"/></pic:nvPicPr></pic:pic><wps:wsp><wps:cNvPr id="5" name="c"/></wps:wsp></x:wgp>'
        found = self.read(par("A", drawing(group, "")))
        self.assertEqual((shown(found), dict(found.left_out)), ([("paragraph", "A"), ("paragraph", "Inside"), ("alt", "A pump")], {"shapes without a text": 1}))

    def test_older_pictures_boxes_and_objects(self):
        old = '<w:r><w:pict><v:group><v:shape alt="An old pump"><v:imagedata r:id="x"/></v:shape><v:shape><v:textbox><w:txbxContent>' + par("Old box") + '</w:txbxContent></v:textbox></v:shape><v:shape><v:textpath string="DRAFT"/></v:shape><v:shape style="position:absolute;visibility:hidden" alt="no"><v:imagedata/></v:shape></v:group></w:pict></w:r>'
        thing = '<w:r><w:object><v:shape><v:imagedata/></v:shape><o:OLEObject ProgID="%s"/></w:object></w:r>'
        found = self.read(par("A", old) + par("B ", thing % "Excel.Sheet.12") + par("C ", thing % "Equation.3"), astray=["\ufffc"])
        self.assertEqual(shown(found), [("paragraph", "A"), ("alt", "An old pump"), ("paragraph", "Old box"), ("paragraph", "DRAFT"), ("paragraph", "B"), ("paragraph", "C \ufffc")])
        self.assertEqual((dict(found.left_out), self.told(found)), ({"embedded objects": 1, "hidden pictures and shapes": 1}, ["a formula is not read"]))

    def test_a_diagram_is_a_list_in_its_own_order(self):
        point = lambda key, text="", kind="node": f'<dgm:pt modelId="{key}" type="{kind}"><dgm:t><a:bodyPr/><a:p><a:r><a:t>{text}</a:t></a:r></a:p></dgm:t></dgm:pt>'  # noqa: E731
        link = lambda a, b, at, kind="parOf": f'<dgm:cxn modelId="{a}{b}" type="{kind}" srcId="{a}" destId="{b}" srcOrd="{at}"/>'  # noqa: E731
        model = ('<dgm:dataModel xmlns:dgm="http://schemas.openxmlformats.org/drawingml/2006/diagram" xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"><dgm:ptLst>' + point(0, kind="doc") + point(3, "Third") + point(1, "First") + point(2, "Inner") + point(4, "arrow", "sibTrans") + point(9, "shown", "pres")
                 + "</dgm:ptLst><dgm:cxnLst>" + link(0, 3, 1) + link(0, 1, 0) + link(1, 2, 0) + link(2, 1, 0) + link(1, 9, 0, "presOf") + "</dgm:cxnLst></dgm:dataModel>")
        inside = drawing('<dgm:relIds r:dm="rId5"/>', "")
        found = self.read(par("Plan", inside), links=[("rId5", "diagramData", "diagrams/data1.xml")], extra={"word/diagrams/data1.xml": model})
        self.assertEqual([(found.text[p.start:p.end], p.attrs.get("depth")) for p in found.parts], [("Plan", None), ("First", 1), ("Inner", 2), ("Third", 1)])
        self.assertEqual(found.places[1][2].where, "word/diagrams/data1.xml /ptLst[1]/pt[3]/t[1]/p[1]")
        self.assertEqual(problems(found), [("1 text beside the entries of a diagram is not read", "word/diagrams/data1.xml /ptLst[1]/pt[5]")])
        self.assertEqual(problems(self.read(par("Plan", inside))), [("the text of a diagram is missing", "word/document.xml /body/p[1]/r[2]/drawing[1]/inline[1]/graphic/graphicData/relIds[1]")])


class RefusalTests(WordCase):
    def refused(self, data, words):
        with self.assertRaises(Malformed) as caught:
            read_word(data)
        self.assertIn(words, str(caught.exception))

    def test_files_that_cannot_be_read_say_why(self):
        data = docx(par("A"))
        parts = unpack(data)
        without = lambda name: pack({k: v for k, v in parts.items() if k != name})  # noqa: E731
        ole = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\0" * 600
        for broken, words in ((b"", "damaged"), (b"PK\x03\x04", "damaged"), (b"%PDF-1.7", "damaged"), (ole, "old format"), (ole + "EncryptedPackage".encode("utf-16-le"), "password"), (without("[Content_Types].xml"), "missing"), (without("word/document.xml"), "missing"),
                              (without("_rels/.rels"), "missing"), (docx(par("A"), main="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"), "Excel"), (docx(par("A"), main="text/plain"), "wrong type"),
                              (pack({"mimetype": "application/vnd.oasis.opendocument.text", "content.xml": "<a/>"}), "OpenDocument"), (pack({**parts, "word/document.xml": parts["word/document.xml"].replace(b"w:document", b"w:styles")}), "something else"),
                              (pack({**parts, "word/document.xml": parts["word/document.xml"][:-40]}), "damaged"), (pack({**parts, "word/document.xml": parts["word/document.xml"].replace(b"w:body", b"w:nobody")}), "no text")):
            self.refused(broken, words)

    def test_a_locked_part_asks_for_the_password(self):
        """Some programs lock the parts one by one and not the file as a whole."""
        data = bytearray(docx(par("A")))
        at = data.find(b"PK\x01\x02")
        while at >= 0:
            data[at + 8] |= 1
            at = data.find(b"PK\x01\x02", at + 4)
        self.refused(bytes(data), "password")

    def test_a_table_that_is_too_large_is_read_as_text(self):
        """A few cells can claim a place far to the right, and each empty place in between costs memory."""
        before, word.GRID = word.GRID, 20
        try:
            small, large = read_word(docx(table(*[row("A", "B")] * 10))), read_word(docx(table(*[row("A", "B")] * 11)))
        finally:
            word.GRID = before
        self.assertEqual((problems(small), {x for x, _ in shown(small)}), ([], {"cell"}))
        self.assertEqual((problems(large), {x for x, _ in shown(large)}), ([("a table is too large and is read as text", "word/document.xml /body/tbl[1]")], {"paragraph"}))

    def test_names_of_parts_have_to_be_safe_and_single(self):
        parts = unpack(docx(par("A")))
        for name in ("../evil.xml", "/evil.xml", "a\\b.xml", "c:evil.xml", "a/./b.xml", "a//b.xml", "a\x01.xml"):
            self.refused(pack({**parts, name: "x"}), "unsafe")
        self.refused(pack({**parts, "WORD/Document.xml": "x"}), "twice")
        self.assertEqual(read_word(pack({**parts, "word/media/a b.png": "x", "word/..x.xml": "x"})).text, "A")

    def test_entities_and_document_types_are_refused(self):
        parts = unpack(docx(par("A")))
        for sneaky in ('<!DOCTYPE x [<!ENTITY a "b">]>', '<!DOCTYPE x SYSTEM "file:///etc/passwd">'):
            text = parts["word/document.xml"].decode().replace("<w:document", sneaky + "<w:document", 1)
            self.refused(pack({**parts, "word/document.xml": text}), "document type")

    def test_other_parts_that_are_damaged_are_told_and_the_text_is_read(self):
        data = docx(par("A", '<w:r><w:footnoteReference w:id="2"/></w:r>') + item("B"), footnotes=f'<w:footnote w:id="2">{par("N")}</w:footnote>', comments="", header1=par("H"), **LISTS)
        parts = unpack(data)
        for name in ("styles", "numbering", "footnotes", "comments", "header1"):
            found = read_word(pack({**parts, f"word/{name}.xml": b"<broken"}))
            self.assertTrue(found.text.startswith("A\n") and "B" in found.text, name)
            self.assertIn(("malformed", f"word/{name}.xml"), [(p.reason, p.place.where) for p in found.problems], name)

    def test_encodings_are_known_or_refused(self):
        text = unpack(docx(par("A")))["word/document.xml"].decode()
        parts = unpack(docx(par("A")))
        self.assertEqual(read_word(pack({**parts, "word/document.xml": text.replace('encoding="UTF-8"', 'encoding="UTF-16"').encode("utf-16")})).text, "A")
        for name in ("nonsense", "shift_jis", "utf-7"):
            with self.assertRaises(Malformed):
                read_word(pack({**parts, "word/document.xml": text.replace('encoding="UTF-8"', f'encoding="{name}"')}))


class HostileTests(WordCase):
    def test_sizes_are_counted_and_not_believed(self):
        """A bomb is a small file whose parts become huge. The limit is lowered here so that the test stays quick."""
        data = docx(par("A" * 200_000), styles=NORMAL + " " * 200_000)
        for name, limit in (("PART", 100_000), ("TOTAL", 300_000), ("TAGS", 20), ("NODES", 5), ("DEPTH", 4), ("SPREAD", 10), ("PARTS", 3), ("NAMES", 3)):
            before = getattr(office, name)
            setattr(office, name, limit)
            try:
                with self.assertRaises(Malformed, msg=name):
                    read_word(data)
            finally:
                setattr(office, name, before)
        self.assertEqual(len(read_word(data).text), 200_000)

    def test_deep_nesting_ends(self):
        deep = "<w:sdt><w:sdtContent>" * 5000 + par("x") + "</w:sdtContent></w:sdt>" * 5000
        with self.assertRaises(Malformed):
            read_word(docx(deep))
        tables = par("x")
        for _ in range(45):
            tables = table(row(cell(tables, par()), "y"), row("1", "2"))
        self.assertIn("x", read_word(docx(tables)).text)

    def test_open_fields_and_wide_tables_cost_no_square_of_time(self):
        begin = time.perf_counter()
        fields = '<w:r><w:fldChar w:fldCharType="begin"/></w:r><w:r><w:fldChar w:fldCharType="separate"/></w:r>'
        read_word(docx(par(fields * 8000, run("x") * 8000, '<w:r><w:fldChar w:fldCharType="end"/></w:r>' * 8000)))
        wide = "".join(row(cell("x"), cell("y"), props=f'<w:gridBefore w:val="{n % 1000}"/>') for n in range(3000))
        read_word(docx(table(wide)))
        self.assertLess(time.perf_counter() - begin, 8)

    def test_wrong_values_are_survived(self):
        """Every number and name of the file can be nonsense."""
        for wrong in ("", "-1", "x", "99999999999999999999", "1.5", "\u0665"):
            body = par("a", style=wrong, props=f'{listed(wrong or 1, wrong)}<w:outlineLvl w:val="{wrong}"/>') + table(row(cell("b", props=f'<w:gridSpan w:val="{wrong}"/><w:vMerge w:val="{wrong}"/>'), "c", props=f'<w:gridBefore w:val="{wrong}"/>'), props=f'<w:tblLook w:val="{wrong}"/>')
            body += par(f'<w:r><w:sym w:font="{wrong}" w:char="{wrong}"/><w:footnoteReference w:id="{wrong}"/></w:r>', field(wrong), "d")
            found = read_word(docx(body, styles=style(wrong, wrong, based=wrong), numbering=shape(0, level(0, "%1%9", wrong, 1)).replace('w:start w:val="1"', f'w:start w:val="{wrong}"') + num(1, 0)))
            self.assertTrue({"a", "b", "c"} <= {x.strip() for x in found.text.split("\n")}, (wrong, found.text))

    def test_damaged_files_never_escape(self):
        """Cut files, turned bytes and lost elements end in a transcript or in a sentence for a person."""
        body = par("Guide", style="Heading1", props=listed(1)) + item("One") + par("B ", field(" REF y ", run("c")), '<w:r><w:footnoteReference w:id="2"/></w:r>') + table(row("A", cell("B", props='<w:vMerge w:val="restart"/>')), row("1", cell("2", props="<w:vMerge/>"))) + par(boxed(par("In")), drawing(PIC))
        data = docx(body, footnotes=f'<w:footnote w:id="2">{par("N")}</w:footnote>', **LISTS)
        parts, chance = unpack(data), random.Random(1107)
        tags = [x for x in data.split(b"\0") if x]
        self.assertTrue(tags)
        read = refused = 0
        for turn in range(700):
            kind = turn % 3
            if kind == 0:
                broken = data[:chance.randrange(len(data))] if turn % 2 else bytearray(data)
                if isinstance(broken, bytearray):
                    for _ in range(chance.randrange(1, 5)):
                        broken[chance.randrange(len(broken))] = chance.randrange(256)
                broken = bytes(broken)
            else:
                name = chance.choice([x for x in parts if x.endswith(".xml") or x.endswith(".rels")])
                text = parts[name].decode()
                if kind == 1:  # Values change places.
                    pieces = text.split('"')
                    for _ in range(chance.randrange(1, 6)):
                        a, b = (chance.randrange(1, max(2, len(pieces) - 1), 2) for _ in range(2))
                        pieces[a] = pieces[b] if chance.random() < .7 else chance.choice(["", "-5", "x", "4294967296", "0"])
                    text = '"'.join(pieces)
                else:  # Elements change their names.
                    names = ["w:p", "w:r", "w:t", "w:tbl", "w:tr", "w:tc", "w:sdt", "w:fldChar", "w:pPr", "w:drawing", "w:num", "w:lvl", "w:style", "w:ins", "w:del", "w:txbxContent"]
                    a, b = chance.sample(names, 2)
                    text = text.replace(f"<{a}>", f"<{b}>").replace(f"<{a} ", f"<{b} ").replace(f"</{a}>", f"</{b}>")
                broken = pack({**parts, name: text})
            try:
                Transcript.decode(read_word(broken).encode()).document()
                read += 1
            except (Malformed, TooMuch) as error:
                self.assertLess(len(str(error)), 300)
                refused += 1
        self.assertGreater(min(read, refused), 100)


if __name__ == "__main__":
    unittest.main()
