"""PowerPoint files: the text of every slide that is shown, with its title, its lists and the shape that holds it."""
from __future__ import annotations

from pathlib import Path
import random
import re
import sys
import time
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests")]

from kazproof.extract import office, slides
from kazproof.extract.slides import read_slides
from kazproof.extract.structured import Malformed
from kazproof.extract.transcript import Piece, Place, Scribe, TooMuch, Transcript
from support.office import BULLET, HEAD, LAYOUT, MASTER, SPACES, XMLNS, item, misplaced, pack, page, pptx, problems, shown, strict, text, unpack

ARABIC = "\u062d\u062f \u0627\u0644\u0637\u0644\u0628\u0627\u062a 500 \u0641\u064a \u0627\u0644\u062f\u0642\u064a\u0642\u0629."
FIELD = '<a:fld id="{1}" type="%s"><a:t>%s</a:t></a:fld>'
MONO = '<a:rPr><a:latin typeface="Consolas"/></a:rPr>'


def title(*content):
    return item(*content, kind="title")


def counted(form="arabicPeriod", start=None):
    return f'<a:buAutoNum type="{form}"{f" startAt={chr(34)}{start}{chr(34)}" if start else ""}/>'


def frame(inside, uri="x", about="", at=""):
    return f'<p:graphicFrame><p:nvGraphicFramePr><p:cNvPr id="5" name="Frame"{about}/><p:cNvGraphicFramePr/><p:nvPr/></p:nvGraphicFramePr>{at}<a:graphic><a:graphicData uri="{uri}">{inside}</a:graphicData></a:graphic></p:graphicFrame>'


def cell(content="", more=""):
    return f'<a:tc{more}><a:txBody><a:bodyPr/>{content if content.startswith("<") else text(content)}</a:txBody></a:tc>'


def table(*rows, first=True):
    return frame(f'<a:tbl><a:tblPr{" firstRow=" + chr(34) + "1" + chr(34) if first else ""}/>{"".join(f"<a:tr>{chr(10).join(x if x.startswith(chr(60)) else cell(x) for x in row)}</a:tr>" for row in rows)}</a:tbl>')


def picture(about="", inside=""):
    return f'<p:pic><p:nvPicPr><p:cNvPr id="6" name="Picture"{about}/><p:cNvPicPr/><p:nvPr>{inside}</p:nvPr></p:nvPicPr></p:pic>'


class SlideCase(unittest.TestCase):
    maxDiff = None

    def read(self, *pages, **parts):
        """Read a presentation and follow every place that the reader names."""
        self.data = pptx(*pages, **parts)
        found = read_slides(self.data)
        self.assertEqual(misplaced(self.data, found), [])
        self.assertEqual(Transcript.decode(found.encode()), found)
        self.document = found.document()
        return found

    def labels(self, found):
        return [p.attrs.get("label") for p in found.parts]


class OrderTests(SlideCase):
    def test_slides_in_the_order_of_the_presentation(self):
        found = self.read(title("Limits") + item("One text"), title("\u062d\u062f\u0648\u062f") + item(ARABIC))
        self.assertEqual(shown(found), [("heading", "Limits"), ("paragraph", "One text"), ("heading", "\u062d\u062f\u0648\u062f"), ("paragraph", ARABIC)])
        self.assertEqual([(p.where, p.page) for _, _, p in found.places][1:3], [("ppt/slides/slide1.xml /cSld/spTree/sp[2]/txBody/p[1]", 1), ("ppt/slides/slide2.xml /cSld/spTree/sp[1]/txBody/p[1]", 2)])
        self.assertEqual((found.unit, found.pages, found.where(0, 3)), ("slide", 2, "slide 1 ppt/slides/slide1.xml /cSld/spTree/sp[1]/txBody/p[1]"))
        data = pptx(item("one"), item("two"))
        parts = unpack(data)
        parts["ppt/presentation.xml"] = re.sub(rb"(<p:sldId [^>]*>)(<p:sldId [^>]*>)", rb"\2\1", parts["ppt/presentation.xml"])
        self.assertEqual(read_slides(pack(parts)).text, "two\none")

    def test_hidden_slides_keep_their_number(self):
        found = self.read(item("a"), page(item("secret"), more=' show="0"'), item("c"))
        self.assertEqual((found.text, [p.page for _, _, p in found.places], found.left_out), ("a\nc", [1, 3], {"hidden slides": 1}))

    def test_the_first_number_can_be_another_one(self):
        self.assertEqual([p.page for _, _, p in self.read(item("a"), item("b"), about=' firstSlideNum="5"').places], [5, 6])
        self.assertEqual([p.page for _, _, p in self.read(item("a"), item("b"), about=' firstSlideNum="0"').places], [None, 1])

    def test_a_slide_belongs_to_its_title_wherever_that_stands(self):
        found = self.read(item("First in the file") + title("The title"), item("No title here"), item("", kind="title") + item("An empty one"), title("Next") + item("x"))
        self.assertEqual(shown(found)[:2], [("heading", "The title"), ("paragraph", "First in the file")])
        self.assertEqual([b.heading for b in self.document.blocks], [(), ("The title",), (), (), (), ("Next",)])

    def test_what_stands_apart_has_no_heading(self):
        """The same rule in the scribe itself: only the next part and what follows it leave the headings behind."""
        scribe, place = Scribe("x", "1"), Place("a")
        scribe.heading(1, [Piece("One", place)])
        scribe.add("paragraph", [Piece("in one", place)])
        scribe.apart()
        scribe.add("paragraph", [Piece(" ", place)])
        scribe.add("paragraph", [Piece("alone", place)])
        scribe.add("paragraph", [Piece("also alone", place)])
        scribe.heading(2, [Piece("Two", place)])
        found = scribe.done()
        self.assertEqual([b.heading for b in found.document().blocks], [(), ("One",), (), (), ()])
        self.assertEqual([p.attrs.get("apart") for p in found.parts], [None, None, True, None, None])

    def test_a_title_in_two_lines_is_one_heading(self):
        found = self.read(title(text("Limits", "<a:br/>", "for all"), "and more"))
        self.assertEqual(shown(found), [("heading", "Limits for all and more")])
        self.assertEqual(len(found.places), 2)

    def test_both_kinds_of_the_format_say_the_same(self):
        data = pptx(title("Limits") + item("One", idx=1) + table(["a", "b"], ["1", "2"]))
        same = pack({k: strict(v.decode()) if k.endswith((".xml", ".rels")) else v for k, v in unpack(data).items()})
        self.assertNotEqual(data, same)
        self.assertEqual(read_slides(same), read_slides(data))


class HolderTests(SlideCase):
    def test_a_placeholder_gets_its_kind_from_the_layout(self):
        """A slide often names only the number of a placeholder."""
        layout = page(item("T", kind="ctrTitle", idx=7), item("B", kind="body", idx=8), item("Page", kind="sldNum", idx=9), root="sldLayout")
        found = self.read(item("Named by the layout", idx=7) + item("Entry", idx=8) + item("77", idx=9), layout=layout)
        self.assertEqual(shown(found), [("heading", "Named by the layout"), ("list_item", "Entry")])
        self.assertEqual(found.left_out, {"dates, footers and numbers of slides": 1})

    def test_signs_in_front_come_from_the_nearest_rule(self):
        """Paragraph, shape, layout, master and the styles of the master, in this order."""
        rule = lambda inside, level=1: f"<a:lvl{level}pPr>{inside}</a:lvl{level}pPr>"  # noqa: E731
        plain, sign = "<a:buNone/>", '<a:buChar char="-"/>'
        form = lambda *pages, **parts: [x for x, _ in shown(self.read(*pages, **parts))]  # noqa: E731
        self.assertEqual(form(item("a", idx=1)), ["list_item"])
        self.assertEqual(form(item(text("a", props=plain), idx=1)), ["paragraph"])
        self.assertEqual(form(item("a", idx=1, rules=rule(plain))), ["paragraph"])
        self.assertEqual(form(item(text("a", props=sign), idx=1, rules=rule(plain))), ["list_item"])
        self.assertEqual(form(item("a", idx=1), layout=page(item("x", idx=1, rules=rule(plain)), root="sldLayout")), ["paragraph"])
        self.assertEqual(form(item("a", idx=1), master=MASTER.replace("<a:lstStyle></a:lstStyle><a:p><a:r><a:t>Text", f"<a:lstStyle>{rule(plain)}</a:lstStyle><a:p><a:r><a:t>Text")), ["paragraph"])
        self.assertEqual(form(item("a", kind="subTitle", idx=30)), ["list_item"])
        self.assertEqual(form(item("a")), ["paragraph"])
        self.assertEqual(form(item("a"), rules=rule(sign)), ["list_item"])
        self.assertEqual(form(item(text("a", level=6), idx=1)), ["paragraph"])

    def test_footers_dates_and_numbers_are_counted(self):
        moving = item(text(FIELD % ("slidenum", "4")), kind="sldNum", idx=4) + item("Company", kind="ftr", idx=3) + item("1 May", kind="dt", idx=2) + item("", kind="ftr", idx=5)
        found = self.read(moving + item(text(FIELD % ("datetime1", "1/5/2026"))) + item(text("Slide ", FIELD % ("slidenum", "4"))))
        self.assertEqual((shown(found), found.left_out, problems(found)), ([("paragraph", "Slide 4")], {"dates, footers and numbers of slides": 4}, []))

    def test_a_layout_that_is_missing_is_told(self):
        data = pptx(title("Still a title") + item("One", idx=1))
        found = read_slides(pack({k: v if "slideLayout1.xml" not in k or "_rels" in k else b"<x/>" for k, v in unpack(data).items()}))
        self.assertEqual(shown(found), [("heading", "Still a title"), ("paragraph", "One")])
        self.assertIn("a layout cannot be read, so titles and lists can be missing", problems(found)[0][0])

    def test_texts_of_the_layout_are_counted_once(self):
        layout = LAYOUT.replace("</p:spTree>", item("Our company") + item("", kind="ftr") + "</p:spTree>")
        master = MASTER.replace("</p:spTree>", item("Secret") + "</p:spTree>")
        self.assertEqual(self.read(item("a"), item("b"), layout=layout, master=master).left_out, {"texts that a layout repeats on its slides": 2})
        self.assertEqual(self.read(page(item("a"), more=' showMasterSp="0"'), layout=layout, master=master).left_out, {})
        self.assertEqual(self.read(item("a"), layout=layout.replace("<p:sldLayout ", '<p:sldLayout showMasterSp="0" '), master=master).left_out, {"texts that a layout repeats on its slides": 1})


class ListTests(SlideCase):
    def test_entries_stand_inside_of_each_other(self):
        found = self.read(item("a", text("b", level=1), text("c", level=1), "d", idx=1))
        items = [p.attrs["item"] for p in found.parts]
        self.assertEqual([(p.attrs["depth"], p.attrs.get("within"), p.attrs["list"], p.attrs["ordered"]) for p in found.parts], [(1, None, 1, False), (2, items[0], 2, False), (2, items[0], 2, False), (1, None, 1, False)])

    def test_every_shape_has_its_own_list(self):
        found = self.read(item("a", idx=1) + item(text("b", props=BULLET)) + item(text("c", props=counted())) + item(text("d", props=counted())))
        self.assertEqual([p.attrs["list"] for p in found.parts], [1, 2, 3, 4])
        self.assertEqual(self.labels(found), [None, None, "1.", "1."])

    def test_numbers_are_counted_as_powerpoint_does_it(self):
        number = lambda x, level=0, **more: text(x, level=level, props=counted(**more))  # noqa: E731
        found = self.read(item(number("a"), number("b"), number("c", 1, form="alphaLcParenR"), number("d", 1, form="alphaLcParenR"), number("e"), "Between", number("f"), number("g", form="romanUcPeriod"), number("h", start=5), number("i", start=5)))
        self.assertEqual(self.labels(found), ["1.", "2.", "a)", "b)", "3.", None, "1.", "I.", "5.", "6."])
        self.assertEqual([p.attrs.get("ordinal") for p in found.parts], [1, 2, 1, 2, 3, None, 1, 1, 5, 6])
        self.assertEqual([p.attrs.get("list") for p in found.parts], [1, 1, 2, 2, 1, None, 3, 4, 5, 5])

    def test_text_of_a_deeper_level_does_not_end_a_list(self):
        number = lambda x, level=0: text(x, level=level, props=counted())  # noqa: E731
        found = self.read(item(number("a"), text("more about a", level=1), number("b"), number("c", 1), number("d"), number("e", 1)))
        self.assertEqual(self.labels(found), ["1.", None, "2.", "1.", "3.", "1."])

    def test_forms_of_numbers(self):
        for form, wanted in (("arabicParenBoth", "(4)"), ("arabicPlain", "4"), ("romanLcParenR", "iv)"), ("alphaUcPeriod", "D."), ("arabic1Minus", "\u062b-"), ("arabic2Minus", "\u062f-")):
            self.assertEqual(self.labels(self.read(item(text("x", props=counted(form, 4))))), [wanted])
        for form, start in (("ea1ChsPeriod", 1), ("circleNumDbPlain", 2), ("alphaLcPeriod", 27), ("", 1)):
            found = self.read(item(text("x", props=counted(form, start))))
            self.assertEqual((self.labels(found), found.parts[0].attrs["ordinal"]), ([None], start))
            self.assertEqual(problems(found), [("the number in front of a paragraph has a form that is not known here", "ppt/slides/slide1.xml /cSld/spTree/sp[1]/txBody/p[1]")])

    def test_a_number_after_an_empty_paragraph_is_not_certain(self):
        found = self.read(item(text("a", props=counted()), text(props=counted()), text("b", props=counted())))
        self.assertEqual(self.labels(found), ["1.", None])
        self.assertEqual([x for x, _ in problems(found)], ["the number in front of a paragraph is not certain"])


class TextTests(SlideCase):
    def test_what_is_crossed_out_does_not_count(self):
        found = self.read(item(text("Costs ", '<a:r><a:rPr strike="sngStrike"/><a:t>5</a:t></a:r>', '<a:r><a:rPr strike="noStrike"/><a:t>7</a:t></a:r>')))
        self.assertEqual((shown(found), found.left_out), ([("paragraph", "Costs 7")], {"texts that are crossed out": 1}))

    def test_a_raised_digit_is_no_other_number(self):
        raised = lambda x, by: f'<a:r><a:rPr baseline="{by}"/><a:t>{x}</a:t></a:r>'  # noqa: E731
        found = self.read(item(text("10", raised("3", 30000), " files of CO", raised("2", -25000), raised("th", 30000), raised("5", 0))))
        self.assertEqual(shown(found), [("paragraph", "10\u00b3 files of CO\u2082th5")])

    def test_code_is_known_by_its_font(self):
        found = self.read(item(text("kazproof  check", look=MONO), "", text("  --all", look=MONO), text("Use ", f"<a:r>{MONO}<a:t>--all</a:t></a:r>", " here")))
        self.assertEqual(shown(found), [("code", "kazproof  check\n\n  --all"), ("paragraph", "Use --all here")])
        self.assertEqual([found.parts[1].codes], [((4, 9),)])
        rules = '<a:lvl1pPr><a:defRPr><a:latin typeface="Courier New"/></a:defRPr></a:lvl1pPr>'
        self.assertEqual(shown(self.read(item("run it", rules=rules))), [("code", "run it")])
        both = '<a:rPr><a:latin typeface="Consolas"/><a:cs typeface="Arial"/></a:rPr>'  # Arabic letters use the second font.
        self.assertEqual([x for x, _ in shown(self.read(item(text("\u0646\u0635", look=both), text("text", look=both))))], ["paragraph", "code"])
        self.assertEqual(shown(self.read(item(text("run it", look='<a:rPr><a:latin typeface="Arial"/></a:rPr>'), rules=rules))), [("paragraph", "run it")])

    def test_a_date_in_a_sentence_is_told(self):
        found = self.read(item(text("As of ", FIELD % ("datetime1", "1/5/2026"))) + title(text("Today ", FIELD % ("datetime1", "1/5/2026"))))
        self.assertEqual([x for x, _ in problems(found)], ["a date that a program fills in anew each time is not read"] * 2)
        self.assertNotIn("2026", found.text)

    def test_formulas_that_are_one_line_are_text(self):
        plain = "<a14:m><m:oMath><m:r><m:t>x=5</m:t></m:r></m:oMath></a14:m>"
        power = "<a14:m><m:oMath><m:sSup><m:e><m:r><m:t>x</m:t></m:r></m:e></m:sSup></m:oMath></a14:m>"
        found = self.read(item(text("So ", plain), text("So ", power)))
        self.assertEqual([x for _, x in shown(found)], ["So x=5", "So \ufffc"])
        self.assertEqual(problems(found), [("a formula is not read", "ppt/slides/slide1.xml /cSld/spTree/sp[1]/txBody/p[2]")])


class TableTests(SlideCase):
    def rows(self, found):
        rows = {}
        for part in found.parts:
            if part.form == "cell":
                rows.setdefault(part.attrs["row"], []).append((found.text[part.start:part.end], part.attrs["header"], part.attrs["column_name"]))
        return list(rows.values())

    def test_tables_and_their_first_row(self):
        found = self.read(table(["Plan", "Limit"], ["Basic", "5"]))
        self.assertEqual(self.rows(found), [[("Plan", True, "Plan"), ("Limit", True, "Limit")], [("Basic", False, "Plan"), ("5", False, "Limit")]])
        self.assertEqual(found.places[-1][2].where, "ppt/slides/slide1.xml /cSld/spTree/graphicFrame[1]/graphic/graphicData/tbl[1]/tr[2]/tc[2]/txBody/p[1]")
        self.assertEqual([[x[1] for x in row] for row in self.rows(self.read(table(["Plan", "Name"], ["Basic", "x"], first=False)))], [[False, False]] * 2)
        self.assertEqual([[x[1] for x in row] for row in self.rows(self.read(table(["Plan", "Limit"], ["Basic", "5"], first=False)))], [[True, True], [False, False]])
        self.assertEqual([[x[1] for x in row] for row in self.rows(self.read(table(["Plan 1", "Limit"], ["Basic", "5"], first=False)))], [[False, False]] * 2)
        self.assertEqual([x[1] for x in self.rows(self.read(table(["Files", "Limit"])))[0]], [False, False])

    def test_merged_cells(self):
        found = self.read(table([cell("Plan", ' rowSpan="2"'), cell("Requests", ' gridSpan="2"'), cell("gone", ' hMerge="1"')], [cell("", ' vMerge="1"'), "per minute", "per day"], ["Basic", "10", "20"]))
        self.assertEqual([[x[0] for x in row] for row in self.rows(found)], [["Plan", "Requests"], ["per minute", "per day"], ["Basic", "10", "20"]])
        self.assertEqual(found.left_out, {"texts in cells that a merged cell covers": 1})
        self.assertEqual([x[2] for x in self.rows(found)[2]], ["Plan", "Requests", "Requests"])

    def test_a_cell_that_nothing_covers_keeps_its_text(self):
        """A wrong mark in the file must not hide a value."""
        found = self.read(table(["a", "b"], [cell("kept", ' hMerge="1"'), cell("5", ' vMerge="1"')], [cell("x", ' gridSpan="2"'), "seen"]))
        self.assertEqual([[x[0] for x in row] for row in self.rows(found)], [["a", "b"], ["kept", "5"], ["x", "seen"]])

    def test_several_paragraphs_and_lists_in_a_cell(self):
        found = self.read(table(["a", cell(text("one", props=counted()) + text("two", props=counted()))], ["b", "c"]))
        self.assertEqual(self.rows(found)[0][1][0], "one two")
        self.assertEqual(found.left_out, {"numbers of lists in tables": 2})

    def test_a_table_without_cells_says_nothing(self):
        for rows in ((), ([],), ([], [])):
            self.assertEqual(shown(self.read(table(*rows, first=False) + item("after"))), [("paragraph", "after")])
        self.assertEqual(self.rows(self.read(table([], ["a", "b"], [], ["c"], first=False))), [[("", False, "")] * 2, [("a", False, ""), ("b", False, "")], [("", False, "")] * 2, [("c", False, ""), ("", False, "")]])

    def test_one_column_is_a_frame_around_text(self):
        self.assertEqual(shown(self.read(table(["One"], ["Two"]))), [("paragraph", "One"), ("paragraph", "Two")])


class ShapeTests(SlideCase):
    def test_groups_are_opened_and_versions_count_once(self):
        group = f'<p:grpSp><p:nvGrpSpPr><p:cNvPr id="1" name="G" descr="Two boxes"/></p:nvGrpSpPr><p:grpSpPr/>{item("Inside")}<p:grpSp><p:nvGrpSpPr><p:cNvPr id="1" name="G"/></p:nvGrpSpPr>{item("Deeper")}</p:grpSp></p:grpSp>'
        both = f'<mc:AlternateContent><mc:Choice Requires="a14">{item("New")}</mc:Choice><mc:Fallback>{item("Old")}</mc:Fallback></mc:AlternateContent>'
        found = self.read(group + both)
        self.assertEqual(shown(found), [("alt", "Two boxes"), ("paragraph", "Inside"), ("paragraph", "Deeper"), ("paragraph", "New")])
        self.assertEqual([p.where.partition("spTree")[2] for _, _, p in found.places], ["/grpSp[1]/nvGrpSpPr[1]/cNvPr[1]/@descr", "/grpSp[1]/sp[1]/txBody/p[1]", "/grpSp[1]/grpSp[1]/sp[1]/txBody/p[1]", "/AlternateContent[1]/Choice[1]/sp[1]/txBody/p[1]"])

    def test_a_version_for_other_programs_is_not_the_one_that_is_shown(self):
        """PowerPoint itself writes objects in a version that needs the old language for drawings."""
        both = '<mc:AlternateContent><mc:Choice{} Requires="{}">' + item("New") + "</mc:Choice><mc:Fallback>" + item("Old") + "</mc:Fallback></mc:AlternateContent>"
        for declared, needed, wanted in ((' xmlns:v="urn:schemas-microsoft-com:vml"', "v", "New"), (' xmlns:n="http://schemas.microsoft.com/office/powerpoint/2099/new"', "a14 n", "New"), (' xmlns:z="urn:example:own"', "z", "Old"), (' xmlns:z="urn:example:own"', "a14 z", "Old"), ("", "", "Old")):
            self.assertEqual(self.read(both.format(declared, needed)).text, wanted, needed)

    def test_pictures(self):
        quiet = picture(inside="").replace('name="Picture"/>', 'name="Picture"><a:extLst><a:ext uri="x"><adec:decorative val="1"/></a:ext></a:extLst></p:cNvPr>')
        found = self.read(picture(' descr="A red valve"') + picture() + quiet + picture(inside='<a:videoFile r:link="rId9"/>') + picture(' hidden="1" descr="gone"'))
        self.assertEqual(shown(found), [("alt", "A red valve")])
        self.assertEqual(found.left_out, {"pictures without an alternative text": 1, "pictures that only decorate": 1, "hidden pictures and shapes": 1})
        self.assertEqual(problems(found), [("a video or a sound is not read", "ppt/slides/slide1.xml /cSld/spTree/pic[4]")])

    def test_a_slide_that_is_only_a_picture_is_told(self):
        found = self.read(picture(), title("Text") + picture(), item("", kind="title"), picture(' descr="A red valve"'))
        self.assertEqual(problems(found), [("a slide holds only pictures", "ppt/slides/slide1.xml")])
        self.assertEqual((found.problems[0].place.page, found.left_out), (1, {"pictures without an alternative text": 2}))

    def test_charts_and_other_objects_are_told(self):
        found = self.read(frame('<c:chart r:id="rId5"/>', about=' descr="Sales by year"') + frame('<p:oleObj r:id="rId6" progId="Excel.Sheet.12"><p:embed/></p:oleObj>') + frame("<x9:thing/>") + '<p:contentPart r:id="rId7"/>' + '<p:cxnSp><p:nvCxnSpPr><p:cNvPr id="9" name="Line"/></p:nvCxnSpPr></p:cxnSp>')
        self.assertEqual(shown(found), [("alt", "Sales by year")])
        self.assertEqual([x for x, _ in problems(found)], ["a chart is not read", "an object on a slide is not read", "handwriting is not read"])
        self.assertEqual(problems(found)[0][1], "ppt/slides/slide1.xml /cSld/spTree/graphicFrame[1]/graphic/graphicData/chart[1]")
        self.assertEqual(found.left_out, {"embedded objects": 1})

    def test_the_entries_of_a_diagram(self):
        points = "".join(f'<dgm:pt modelId="{n}" type="{kind}"><dgm:t><a:p><a:r><a:t>{words}</a:t></a:r></a:p></dgm:t></dgm:pt>' for n, kind, words in ((0, "doc", ""), (1, "node", "Pay"), (2, "node", "Order"), (3, "node", "By card"), (4, "sibTrans", "then"), (5, "pres", "")))
        model = f'{HEAD}<dgm:dataModel {XMLNS}><dgm:ptLst>{points}</dgm:ptLst><dgm:cxnLst>' + "".join(f'<dgm:cxn modelId="{9 + n}" srcId="{a}" destId="{b}" srcOrd="{o}"/>' for n, (a, b, o) in enumerate(((0, 1, 1), (0, 2, 0), (1, 3, 0), (3, 1, 0)))) + "</dgm:cxnLst></dgm:dataModel>"
        parts = dict(links={0: [("rId5", "diagramData", "../diagrams/data1.xml")]}, extra={"ppt/diagrams/data1.xml": model})
        found = self.read(frame('<dgm:relIds r:dm="rId5"/>'), **parts)
        self.assertEqual([(found.text[p.start:p.end], p.attrs["depth"]) for p in found.parts], [("Order", 1), ("Pay", 1), ("By card", 2)])
        self.assertEqual((found.places[0][2].where, found.places[0][2].page), ("ppt/diagrams/data1.xml /ptLst[1]/pt[3]/t[1]/p[1]", 1))
        self.assertEqual([x for x, _ in problems(found)], ["1 text beside the entries of a diagram is not read"])
        self.assertEqual([x for x, _ in problems(self.read(frame('<dgm:relIds r:dm="rId7"/>')))], ["the text of a diagram is missing"])

    def test_what_lies_beside_the_slide_is_not_shown(self):
        """The slide is 12192000 wide and 6858000 high."""
        found = self.read(item("right", at=(12_200_000, 0, 100, 100)) + item("left", at=(-200, 0, 100, 100)) + item("below", at=(0, 6_900_000, 100, 100)) + item("above", at=(0, -200, 100, 100)) + item("half", at=(12_000_000, 0, 500_000, 100)) + item("flat", at=(0, 0, 0, 0)) + item("hidden", about=' hidden="1"') + item("last"))
        self.assertEqual((found.text, found.left_out), ("half\nflat\nlast", {"texts and pictures beside a slide": 4, "hidden pictures and shapes": 1}))
        inside = '<p:grpSp><p:nvGrpSpPr><p:cNvPr id="1" name="G"/></p:nvGrpSpPr><p:grpSpPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="1000" cy="1000"/><a:chOff x="{0}" y="0"/><a:chExt cx="1000" cy="1000"/></a:xfrm></p:grpSpPr>{1}</p:grpSp>'
        self.assertEqual(self.read(inside.format(20_000_000, item("seen", at=(20_000_100, 0, 100, 100)) + item("gone", at=(40_000_000, 0, 100, 100)))).text, "seen")

    def test_a_shape_without_a_text_is_counted(self):
        self.assertEqual(self.read(item() + item("", kind="body", idx=1) + item("x")).left_out, {"shapes without a text": 1})

    def test_notes_comments_and_links_are_counted(self):
        notes = page(item("Say this", kind="body", idx=1) + item("3", kind="sldNum"), root="notes")
        old = f'{HEAD}<p:cmLst {XMLNS}><p:cm><p:text>secret</p:text></p:cm><p:cm/></p:cmLst>'
        new = f'{HEAD}<k:cmLst xmlns:k="{SPACES["x9"]}"><k:cm><k:replyLst><k:reply/></k:replyLst></k:cm></k:cmLst>'
        links = {0: [("rId5", "notesSlide", "../notesSlides/n1.xml"), ("rId6", "comments", "../comments/c1.xml"), ("rId7", "comments", "../comments/c2.xml"), ("rId8", "hyperlink", "https://example.invalid/", "x")], 1: [("rId5", "notesSlide", "../notesSlides/n2.xml")]}
        found = self.read(item("a"), item("b"), links=links, extra={"ppt/notesSlides/n1.xml": notes, "ppt/notesSlides/n2.xml": notes.replace("Say this", ""), "ppt/comments/c1.xml": old, "ppt/comments/c2.xml": new, "ppt/vbaProject.bin": b"x"})
        self.assertEqual((found.text, found.left_out), ("a\nb", {"notes of the speaker": 1, "comments": 4, "addresses of links": 1, "macros": 1}))
        plain_box = page(item("LibreOffice writes notes into a plain box"), root="notes")
        self.assertEqual(self.read(item("a"), links={0: links[0][:1]}, extra={"ppt/notesSlides/n1.xml": plain_box}).left_out, {"notes of the speaker": 1})


class HostileTests(SlideCase):
    def test_other_files_are_refused(self):
        for data in (b"", b"PK", pack({"a": "b"}), pptx()):
            with self.assertRaises(Malformed):
                read_slides(data)

    def test_one_bad_slide_does_not_take_the_others_along(self):
        found = self.read(item("a"), f"{HEAD}<p:sld><p:cSld>", item("c"))
        self.assertEqual((found.text, [p.place.page for p in found.problems]), ("a\nc", [2]))
        data = unpack(self.data)
        found = read_slides(pack({k: v for k, v in data.items() if not k.endswith("slides/slide3.xml")}))
        self.assertEqual((found.text, [(p.detail, p.place.where, p.place.page) for p in found.problems][1]), ("a", ("a slide is missing", "ppt/presentation.xml /sldIdLst[1]/sldId[3]", 3)))
        data["ppt/_rels/presentation.xml.rels"] = data["ppt/_rels/presentation.xml.rels"].replace(b"slide3.xml", b"slide1.xml")
        found = read_slides(pack(data))  # The same slide twice would say everything twice.
        self.assertEqual((found.text, [(p.detail, p.place.where, p.place.page) for p in found.problems][1]), ("a", ("a slide is missing", "ppt/presentation.xml /sldIdLst[1]/sldId[3]", 3)))

    def test_sizes_are_counted_and_not_believed(self):
        data = pptx(item("x", item("y")), item("z" * 50_000), layout=LAYOUT + " " * 100_000)
        for name, limit in (("PART", 40_000), ("TOTAL", 60_000), ("TAGS", 30), ("NODES", 10), ("DEPTH", 3), ("SPREAD", 200), ("PARTS", 3)):
            before = getattr(office, name)
            setattr(office, name, limit)
            try:
                self.assertTrue(read_slides(data).problems, name)
            except Malformed:
                pass
            finally:
                setattr(office, name, before)
        self.assertEqual(read_slides(data).problems, ())

    def test_deep_groups_end(self):
        deep = "<p:grpSp>" * 5000 + item("x") + "</p:grpSp>" * 5000
        self.assertEqual(len(read_slides(pptx(deep, item("kept"))).problems), 1)
        self.assertEqual(read_slides(pptx("<p:grpSp>" * 150 + item("x") + "</p:grpSp>" * 150)).text, "x")

    def test_large_tables_cost_no_square_of_time(self):
        begin = time.perf_counter()
        steps = [[cell("x") if n < 119 - y else cell("x", f' gridSpan="{y + 1}" rowSpan="120"') if n == 119 - y else cell("", ' hMerge="1" vMerge="1"') for n in range(120)] for y in range(120)]
        read_slides(pptx(table(*steps)))
        before, slides.GRID = slides.GRID, 100
        try:
            found = read_slides(pptx(table(*[["a"] * 20] * 6) + item("after")))
        finally:
            slides.GRID = before
        self.assertEqual(([x for x, _ in problems(found)], found.text), (["a table is too large and is not read"], "after"))
        self.assertLess(time.perf_counter() - begin, 5)

    def test_nonsense_never_stops_the_reading(self):
        for wrong in ("", "-1", "x", "99999999999999999999", "1.5", "\u0665"):
            shapes = item("kept", idx=1).replace('idx="1"', f'idx="{wrong}" type="{wrong}"') + item(text("a", props=f'<a:buAutoNum type="{wrong}" startAt="{wrong}"/>').replace("<a:pPr>", f'<a:pPr lvl="{wrong}">'), at=(5, wrong, wrong, wrong) if wrong != "-1" else ())
            shapes += table([cell("b", f' gridSpan="{wrong}" rowSpan="{wrong}" hMerge="{wrong}"'), "c"], ["d", "e"]) + frame(f'<dgm:relIds r:dm="{wrong}"/>')
            found = read_slides(pptx(shapes, about=f' firstSlideNum="{wrong}"').replace(b"", b""))
            self.assertTrue({"kept", "a", "c", "d", "e"} <= set(found.text.split("\n")), wrong)

    def test_damaged_files_never_escape(self):
        group = f'<p:grpSp><p:nvGrpSpPr><p:cNvPr id="1" name="G"/></p:nvGrpSpPr><p:grpSpPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="9" cy="9"/><a:chOff x="0" y="0"/><a:chExt cx="9" cy="9"/></a:xfrm></p:grpSpPr>{item("In", at=(1, 1, 5, 5))}</p:grpSp>'
        data = pptx(title("Limits") + item("One", text("Two", level=1), text("n", props=counted()), idx=1) + table([cell("A", ' gridSpan="2"'), cell("", ' hMerge="1"')], ["1", "2"]) + group, item(ARABIC, kind="body", idx=1) + picture(' descr="P"'))
        parts, chance = unpack(data), random.Random(3112)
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
                name = chance.choice([x for x in parts if x.endswith((".xml", ".rels"))])
                words = parts[name].decode()
                if kind == 1:  # Values change places.
                    pieces = words.split('"')
                    for _ in range(chance.randrange(1, 6)):
                        a, b = (chance.randrange(1, max(2, len(pieces) - 1), 2) for _ in range(2))
                        pieces[a] = pieces[b] if chance.random() < .7 else chance.choice(["", "-5", "x", "4294967296", "0"])
                    words = '"'.join(pieces)
                else:  # Elements change their names.
                    names = ["p:sp", "p:grpSp", "p:pic", "p:txBody", "a:p", "a:r", "a:t", "a:pPr", "a:tbl", "a:tr", "a:tc", "p:nvPr", "p:ph", "p:cNvPr", "a:xfrm", "a:off", "p:spTree", "a:lvl1pPr", "p:sldId"]
                    a, b = chance.sample(names, 2)
                    words = re.sub(rf"(</?){a}(?=[ />])", rf"\g<1>{b}", words)
                broken = pack({**parts, name: words})
            try:
                Transcript.decode(read_slides(broken).encode()).document()
                read += 1
            except (Malformed, TooMuch) as error:
                self.assertLess(len(str(error)), 300)
                refused += 1
        self.assertGreater(min(read, refused), 100)


if __name__ == "__main__":
    unittest.main()
