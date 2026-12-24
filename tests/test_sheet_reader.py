"""Excel files: every value as Excel shows it, in the table it belongs to, with the cell that holds it."""
from __future__ import annotations

from pathlib import Path
import random
import re
import sys
import time
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests")]

from kazproof.extract import office, sheets
from kazproof.extract.formats import BUILT_IN, compiled
from kazproof.extract.sheets import quoted, read_sheets
from kazproof.extract.structured import Malformed
from kazproof.extract.transcript import Piece, Place, Scribe, TooMuch, Transcript
from support.office import HEAD, SPACES, XMLNS, line, lines, looks, pack, plain, problems, relations, sheet, shown, stored, strict, unpack, value, xlsx

ARABIC = ["\u0627\u0644\u062e\u0637\u0629", "\u0627\u0644\u0633\u0639\u0631", "\u0623\u0633\u0627\u0633\u064a\u0629"]


def shared(at, where, style=0):
    return value(where, f"<v>{at}</v>", style, t="s")


def drawing(*anchors, extra=()):
    """A sheet that has a drawing, and the parts that belong to it."""
    parts = {"xl/drawings/drawing1.xml": f"{HEAD}<xdr:wsDr {XMLNS}>{''.join(anchors)}</xdr:wsDr>"}
    if extra:
        parts["xl/drawings/_rels/drawing1.xml.rels"] = relations(*extra)
    return {"links": {0: [("rId1", "drawing", "../drawings/drawing1.xml")]}, "extra": parts}


def anchor(inside, col=3, row=4):
    return f"<xdr:twoCellAnchor><xdr:from><xdr:col>{col}</xdr:col><xdr:colOff>0</xdr:colOff><xdr:row>{row}</xdr:row></xdr:from><xdr:to/>{inside}<xdr:clientData/></xdr:twoCellAnchor>"


def shape(*texts, about="", tag="sp"):
    body = "".join(f"<a:p><a:r><a:t>{x}</a:t></a:r></a:p>" for x in texts)
    return f'<xdr:{tag}><xdr:nvSpPr><xdr:cNvPr id="2" name="Box 1"{about}/></xdr:nvSpPr><xdr:txBody><a:bodyPr/>{body}</xdr:txBody></xdr:{tag}>'


PICTURE = '<xdr:pic><xdr:nvPicPr><xdr:cNvPr id="3" name="Picture 1"%s/></xdr:nvPicPr></xdr:pic>'
WITH_DRAWING = '<drawing r:id="rId1"/>'


class SheetCase(unittest.TestCase):
    maxDiff = None

    def read(self, *rows, changed=False, **parts):
        """Read a workbook and look up every cell that the reader names. Texts have to stand there as they are said, if nothing in the file changes them."""
        self.data = xlsx(*rows, **parts)
        found = read_sheets(self.data)
        for start, end, place in found.places:
            if "!" in place.where and " xl/" not in place.where:
                said = stored(self.data, place.where)
                self.assertTrue(said is not None or "drawing" in str(parts), place.where)
                if said and not changed and not re.fullmatch(r"[-+0-9.Ee]+", said):
                    self.assertIn(plain(found.text[start:end]), plain(said), place.where)
        self.assertEqual(Transcript.decode(found.encode()), found)
        self.document = found.document()
        return found

    def cells(self, found, table=1):
        """The rows of a table with their texts."""
        rows = {}
        for part in found.parts:
            if part.form == "cell" and part.attrs["table"] == table:
                rows.setdefault(part.attrs["row"], []).append(found.text[part.start:part.end])
        return list(rows.values())

    def headers(self, found, table=1):
        return sum(1 for p in {(p.attrs["row"], p.attrs["header"]) for p in found.parts if p.form == "cell" and p.attrs["table"] == table} if p[1])

    def one(self, content, style=0, codes=(), **parts):
        """What the only cell of a sheet says."""
        found = self.read(line(1, content if isinstance(content, str) and content.startswith("<c ") else value("A1", content, style)), styles=looks(*codes), changed=True, **parts)
        return "\n".join(text for form, text in shown(found) if form != "heading")


class TextTests(SheetCase):
    def test_texts_stand_in_the_file_in_three_ways(self):
        strings = "<si><t>Basic</t></si><si><r><t>Pro </t></r><r><rPr><b/></rPr><t>plan</t></r></si>"
        rows = f'<row r="1">{shared(0, "A1")}{value("B1", "Text inside")}{value("C1", "from a formula", formula="A1")}</row><row r="2">{shared(1, "A2")}{shared(0, "B2")}</row>'
        found = self.read(rows, strings=strings)
        self.assertEqual(self.cells(found), [["Basic", "Text inside", "from a formula"], ["Pro plan", "Basic", ""]])
        self.assertEqual([found.where(p.start, p.end) for p in found.parts if p.end > p.start], ["Sheet1", "Sheet1!A1", "Sheet1!B1", "Sheet1!C1", "Sheet1!A2", "Sheet1!B2"])

    def test_readings_above_the_words_are_no_words(self):
        found = self.read(f'<row r="1">{shared(0, "A1")}</row>', strings="<si><t>\u6771\u4eac</t><rPh sb='0' eb='2'><t>\u30c8\u30a6\u30ad\u30e7\u30a6</t></rPh></si>")
        self.assertEqual(shown(found)[1], ("paragraph", "\u6771\u4eac"))

    def test_signs_that_xml_cannot_hold_are_decoded(self):
        self.assertEqual(self.one("a_x0041_b"), "aAb")
        self.assertEqual(self.one("one_x000D_\ntwo"), "one two")
        self.assertEqual(self.one("_x005F_x0041_"), "_x0041_")
        self.assertEqual(self.one("max_x and x_0041_"), "max_x and x_0041_")

    def test_what_is_crossed_out_does_not_count(self):
        strings = "<si><r><t>Costs </t></r><r><rPr><strike/></rPr><t>5</t></r><r><rPr><strike val='0'/></rPr><t>7</t></r></si>"
        found = self.read(f'<row r="1">{shared(0, "A1")}</row><row r="3">{value("A3", "Old text", 1)}</row>', strings=strings, styles=looks(fonts=("<strike/>",), cells=[(0, 1)]), changed=True)
        self.assertEqual(shown(found)[1:], [("paragraph", "Costs 7")])
        self.assertEqual(found.left_out, {"texts that are crossed out": 2})

    def test_a_raised_digit_is_no_other_number(self):
        strings = "<si><r><t>10</t></r><r><rPr><vertAlign val='superscript'/></rPr><t>3</t></r><r><t> files</t></r></si>"
        self.assertEqual(shown(self.read(f'<row r="1">{shared(0, "A1")}</row>', strings=strings))[1][1], "10\u00b3 files")
        found = self.read(line(1, value("A1", "2", 1)), styles=looks(fonts=("<vertAlign val='subscript'/>",), cells=[(0, 1)]))
        self.assertEqual(shown(found)[1][1], "\u2082")

    def test_fonts_of_signs_and_of_code(self):
        styles = looks(fonts=('<name val="Wingdings"/>', '<name val="Consolas"/>'), cells=[(0, 1), (0, 2)])
        found = self.read(line(1, value("A1", "\u00fc", 1), value("B1", "a", 1)) + line(3, value("A3", "kazproof check", 2)), styles=styles)
        self.assertEqual(self.cells(found), [["\u2713", "\ufffd"]])
        self.assertEqual(problems(found), [("1 cell with a sign that has no known letter", "Sheet1!B1")])
        self.assertEqual(shown(found)[-1], ("code", "kazproof check"))

    def test_a_font_that_the_whole_book_uses_says_nothing_about_code(self):
        styles = looks().replace('<name val="Calibri"/>', '<name val="Consolas"/>')
        self.assertEqual(shown(self.read(line(1, "Just a text"), styles=styles))[1], ("paragraph", "Just a text"))


class NumberTests(SheetCase):
    def test_formats_show_what_excel_shows(self):
        """These answers were given by Excel. White space that only fills a column does not count."""
        cases = {
            "General": {"5": "5", "0.333333333333333": "0.333333333", "1234567890.55": "1234567891", "0.00001": "0.00001", "0.00012345678901": "0.000123457", "0.0000123456789": "1.23457E-05", "1E+20": "1E+20", "-0.5": "-0.5", "0.1": "0.1", "2.50": "2.5"},
            "0": {"0.5": "1", "2.5": "3", "-0.4": "0", "-0.5": "-1", "1234.5678": "1235"}, "0.00": {"1.005": "1.01", "2.675": "2.68", "2.6749999999999998": "2.68", "-0.001": "0.00", "5": "5.00"},
            "#,##0": {"1234567": "1,234,567", "999": "999", "-1234.5": "-1,235"}, "#,##0.00": {"1234.5": "1,234.50", "0": "0.00"}, "0.0%": {"0.125": "12.5%", "1": "100.0%"}, "0%": {"0.075": "8%"}, "$#,##0.00": {"-1234.5": "-$1,234.50"},
            "#,##0.00\\ [$\u20ac-407]": {"5": "5.00 \u20ac"}, "0.0,\"k\"": {"1234": "1.2k"}, "0.00,,\"M\"": {"2500000": "2.50M"}, "0\" GB\"": {"10": "10 GB"}, "#.##": {"5": "5.", "0.5": ".5"}, "#": {"0": "", "7": "7"},
            "0.00E+00": {"12345": "1.23E+04", "0": "0.00E+00", "0.00099999": "1.00E-03"}, "##0.0E+0": {"12345": "12.3E+3", "0.0001235": "123.5E-6"}, "000-000": {"5551234": "5551-234", "12": "000-012"},
            "#,##0;(#,##0)": {"-5": "(5)", "5": "5"}, '#,##0;-#,##0;"none"': {"0": "none", "-7": "-7"}, "0.0;-0.0;;@": {"0": ""}, ";;;": {"5": ""}, '[>=1000]0.0,"k";0': {"1500": "1.5k", "12": "12", "-3": "-3"}, "[Red]0": {"5": "5"}, "[>100]0.0": {"150": "150.0", "5": "5", "-5": "-5"}, "[<5]0;0.0": {"-5": "-5", "7": "7.0"}, "[<0]0;0.0": {"-5": "5"}, "[<=0]0;0.0": {"-10": "-10"},
            '[=1]0 "day";0 "days"': {"1": "1 day", "7": "7 days", "-7": "-7 days"}, "[<1]0%;0.0": {"0.25": "25%", "1.5": "1.5"}, '[>=1000000]0.0,,"M";[>=1000]0.0,"K";0': {"2500000": "2.5M", "1500": "1.5K", "150": "150", "-5": "-5"},
            "# ?/?": {"0.5": "1/2", "5.25": "5 1/4", "-12.75": "-12 3/4", "5": "5", "0.01": "0"}, "# ??/??": {"3.14159": "3 1/7"}, "# ?/8": {"0.5": "4/8", "12.875": "12 7/8"}, "# ??/100": {"5.25": "5 25/100"}, "?/?": {"1.5": "3/2"}, "# 0/8": {"5": "5 0/8"},
            "yyyy-mm-dd": {"46000": "2025-12-09", "60": "1900-02-29", "59": "1900-02-28", "61": "1900-03-01", "1": "1900-01-01"}, "d mmm yyyy": {"46000.75": "9 Dec 2025"}, "dddd, mmmm d": {"46000": "Tuesday, December 9", "1": "Sunday, January 1"},
            "h:mm": {"0.75": "18:00", "0.99999": "23:59", "0.999999": "0:00"}, "h:mm AM/PM": {"0.75": "6:00 PM", "0": "12:00 AM", "0.5": "12:00 PM"}, "[h]:mm": {"1.5": "36:00"}, "[mm]:ss": {"0.1": "144:00"}, "mm:ss.0": {"0.00001": "00:00.9"},
            "yyyy-mm-dd hh:mm:ss": {"46000.773125": "2025-12-09 18:33:18"}, "d/m/yy h:mm": {"46000.773125": "9/12/25 18:33"}, "h:mm mm": {"46000.773125": "18:33 12"}, "mm:ss": {"0.0123": "17:43"}, "h d m": {"46000.773125": "18 9 33"}, "mmmmm": {"46000": "D"}}
        for code, pairs in cases.items():
            for stored_as, wanted in pairs.items():
                found = compiled(code).show(stored_as)
                self.assertEqual((" ".join(found.text.split()), found.certain), (wanted, True), (code, stored_as))

    def test_languages_and_their_digits(self):
        cases = {"[$-401]d mmmm yyyy": "9 \u062f\u064a\u0633\u0645\u0628\u0631 2025", "[$-801]mmmm": "\u0643\u0627\u0646\u0648\u0646\u00a0\u0627\u0644\u0623\u0648\u0644", "[$-ar-LB]mmmm": "\u0643\u0627\u0646\u0648\u0646\u00a0\u0627\u0644\u0623\u0648\u0644", "[$-401]dddd": "\u0627\u0644\u062b\u0644\u0627\u062b\u0627\u0621",
                 "[$-2010401]d/m/yyyy": "\u0669/\u0661\u0662/\u0662\u0660\u0662\u0665", "[$-407]mmmm yyyy": "Dezember 2025", "[$-40C]d mmm": "9 d\u00e9c.", "[$-409]mmmm": "December", "mmmm": "December", "[$-401]h:mm AM/PM": "6:00 \u0645", "[$-41F]AM/PM": "\u00d6S"}
        for code, wanted in cases.items():
            self.assertEqual((compiled(code).show("46000.75").text, compiled(code).show("46000.75").certain), (wanted, True), code)
        self.assertEqual(compiled("[$-2000401]#,##0.00").show("1234.5").text, "\u0661,\u0662\u0663\u0664.\u0665\u0660")
        self.assertEqual(compiled("[$-2000401]0;(0)").show("-5").text, "(\u0665)")
        self.assertEqual(compiled("0;[$-2000401](0)").show("-5").text, "(5)")

    def test_what_is_not_known_is_told_and_not_guessed(self):
        """The stored value stands there instead, and a date in the form that nobody can read in two ways."""
        for code, stored_as, wanted in (("[$-419]mmmm", "46000", "2025-12-09"), ("[$-2060401]d/m/yyyy", "46000.75", "2025-12-09 18:00"), ("b2d/m/yyyy", "46000", "2025-12-09"), ("0.0;zero", "-5", "-5"), ("yyyy-mm-dd", "-1", "-1"), ("yyyy", "2958466", "2958466"), ("[<5]0;[<9]0.0", "12", "12"), ("0..0", "5", "5"),
                                        ("0%E+0", "5", "5"), ("d [h]", "46000", "2025-12-09"), ("[$-1E000401]0", "5", "5"), ("[$-2000401]0.\"5\"", "3", "3"), ("[$-es-MX]mmmm", "46000", "2025-12-09"), ("q0", "5", "5"), ("0;[>5]0", "-5", "-5"), ("0/4", "46000", "46000")):
            found = compiled(code).show(stored_as)
            self.assertEqual((found.text, found.certain), (wanted, False), code)
        found = self.read(line(1, value("A1", 46000, 1), value("B1", 5, 2)), styles=looks("[$-419]mmmm", "0"))
        self.assertEqual((self.cells(found), problems(found)), ([["2025-12-09", "5"]], [("the format of 1 value is not certain, the stored one is shown", "Sheet1!A1")]))
        for text in ("x", "", "nan", "1_000", "\u0663", "1e999", "inf"):
            self.assertEqual((compiled("0.00").show(text).text, compiled("0.00").show(text).certain), (text, False))

    def test_a_date_that_follows_the_computer_has_one_form(self):
        self.assertEqual(self.one(46000, 1, ["[$-F800]dddd, mmmm dd, yyyy"]), "2025-12-09")
        self.assertEqual(self.one(0.75, 1, ["[$-F400]h:mm:ss AM/PM"]), "18:00")
        for number, wanted in ((14, "2025-12-09"), (22, "2025-12-09 18:00")):
            styles = looks("0").replace('numFmtId="164" fontId', f'numFmtId="{number}" fontId')
            self.assertEqual(shown(self.read(line(1, value("A1", 46000.75, 1)), styles=styles))[1][1], wanted)

    def test_formats_that_need_no_definition(self):
        for number, wanted in ((1, "5"), (2, "5.40"), (4, "5.40"), (9, "540%"), (10, "540.00%"), (11, "5.40E+00"), (12, "5 2/5"), (15, "5-Jan-00"), (37, "5"), (39, "5.40"), (49, "5.4")):
            self.assertEqual(" ".join(compiled(BUILT_IN[number]).show("5.4").text.split()), wanted, number)
        styles = looks("0").replace('numFmtId="164" fontId', 'numFmtId="44" fontId')
        found = self.read(line(1, value("A1", 5.4, 1)), styles=styles)
        self.assertEqual((shown(found)[1][1], problems(found)), ("5.4", [("the format of 1 value is not certain, the stored one is shown", "Sheet1!A1")]))

    def test_a_book_can_count_its_days_from_1904(self):
        self.assertEqual(self.one(44538, 1, ["yyyy-mm-dd"], book='<workbookPr date1904="1"/>'), "2025-12-09")
        self.assertEqual(self.one(44538, 1, ["yyyy-mm-dd"], book='<workbookPr date1904="0"/>'), "2021-12-08")
        self.assertEqual(self.one(1.5, 1, ["[h]:mm"], book='<workbookPr date1904="1"/>'), "36:00")

    def test_dates_that_are_written_out(self):
        for text, wanted in (("2025-12-09", "2025-12-09"), ("2025-12-09T18:00:00", "2025-12-09"), ("1900-02-28", "1900-02-28"), ("1900-03-01T00:00:00Z", "1900-03-01")):
            for book in ("", '<workbookPr date1904="1"/>') if text > "1904" else ("",):
                self.assertEqual(self.one(value("A1", f"<v>{text}</v>", 1, t="d"), codes=["yyyy-mm-dd"], book=book), wanted)
        self.assertEqual(self.one(value("A1", "<v>soon</v>", 1, t="d"), codes=["yyyy-mm-dd"]), "soon")

    def test_truth_values_and_errors(self):
        found = self.read(f'<row r="1">{value("A1", True)}{value("B1", False)}{value("C1", "<v>#N/A</v>", t="e")}</row>')
        self.assertEqual(self.cells(found), [["TRUE", "FALSE", "#N/A"]])
        self.assertEqual(self.one(True, 1, ['0;0;0;@" now"']), "TRUE now")

    def test_text_in_a_cell_with_a_format(self):
        for code, wanted in (("0.00", "x"), ('@" units"', "x units"), ('0;-0;0;"about "@', "about x"), ("@", "x"), ("yyyy", "x")):
            self.assertEqual(self.one("x", 1, [code]), wanted, code)

    def test_values_that_a_format_hides_are_counted(self):
        found = self.read(line(1, value("A1", 5, 1), value("B1", "secret", 1), value("C1", 0, 2), value("D1", "x")), styles=looks(";;;", "0;-0;;@"))
        self.assertEqual((shown(found)[1:], found.left_out), ([("paragraph", "x")], {"values that their format hides": 3}))
        found = self.read(sheet(line(1, 0, 5), '<sheetViews><sheetView showZeros="0"/></sheetViews>'))
        self.assertEqual((shown(found)[1:], found.left_out), ([("paragraph", "5")], {"values that their format hides": 1}))

    def test_without_its_styles_a_number_is_not_certain(self):
        found = self.read(line(1, value("A1", 46000, 1), 5), styles=f"{HEAD}<styleSheet")
        self.assertEqual([x for x, _ in problems(found)][1:], ["the format of 1 value is not certain, the stored one is shown"])
        self.assertIn("the styles, which say how numbers look, cannot be read", problems(found)[0][0])
        self.assertEqual(problems(found)[1][1], "Sheet1!A1")


class BookTests(SheetCase):
    def test_sheets_in_their_order_with_their_names(self):
        found = self.read(lines(["one"]), lines(["two"]), lines(["three"]), names=["Prices", "Price list", "\u0627\u0644\u0623\u0633\u0639\u0627\u0631"])
        self.assertEqual(shown(found), [("heading", "Prices"), ("paragraph", "one"), ("heading", "Price list"), ("paragraph", "two"), ("heading", "\u0627\u0644\u0623\u0633\u0639\u0627\u0631"), ("paragraph", "three")])
        self.assertEqual([p.where for _, _, p in found.places][1::2], ["Prices!A1", "'Price list'!A1", "\u0627\u0644\u0623\u0633\u0639\u0627\u0631!A1"])
        self.assertEqual((found.unit, found.pages), ("", 0))

    def test_names_are_quoted_as_excel_does_it(self):
        for name in ("Price list", "2024", "A1", "XFD1", "x-y", "R1C1", "r2", "C5", "RC", "TRUE", "1a", "x&y", "A1048576", "\u20ac", "\u0627\u0644\u0623\u0633\u0639\u0627\u0631 2", ".a", "FY24", "C1_a", "\u0662\u0660\u0662\u0664"):
            self.assertEqual(quoted(name), f"'{name}'")
        self.assertEqual(quoted("x'y"), "'x''y'")
        for name in ("Prices", "a.b", "_x", "XFE1", "A1048577", "A0", "Sheet1", "Limits2", "\u0627\u0644\u0623\u0633\u0639\u0627\u06312", "a1b", "AAAA1", "R1048577", "x\u00b2", "\u65e5\u672c", "C0", "RCx"):
            self.assertEqual(quoted(name), name)

    def test_hidden_sheets_are_counted(self):
        found = self.read(lines(["a"]), lines(["b"]), lines(["c"]), states={0: "hidden", 1: "veryHidden", 2: "visible"})
        self.assertEqual((shown(found), found.left_out), ([("heading", "Sheet3"), ("paragraph", "c")], {"hidden sheets": 2}))

    def test_hidden_rows_and_columns_are_counted(self):
        rows = line(1, "a", "b", "c", "d") + line(2, "e", "f", "g", hidden="1") + line(3, "h", "i", "j", "k") + line(4, "l", ht="0", customHeight="1") + line(5, None, "only hidden") + line(6, hidden="1")
        found = self.read(sheet(rows, '<cols><col min="2" max="2" hidden="1" width="9"/><col min="4" max="4" width="0"/></cols>'))
        self.assertEqual(self.cells(found), [["a", "c"], ["h", "j"]])
        self.assertEqual(found.left_out, {"hidden rows": 2, "hidden columns": 2})

    def test_a_hidden_row_leaves_no_gap(self):
        rows = line(1, "a", 1) + line(2, "b", 2, hidden="1") + line(3, "c", 3)
        self.assertEqual(self.cells(self.read(rows)), [["a", "1"], ["c", "3"]])
        self.assertEqual(len(shown(self.read(rows.replace(' hidden="1"', "").replace("<v>2</v>", "").replace("<t xml:space=\"preserve\">b</t>", "")))), 5)

    def test_rows_that_are_not_listed_can_be_hidden(self):
        found = self.read(sheet(line(1, "a", 1) + line(5, "b", 2), '<sheetFormatPr defaultRowHeight="15" zeroHeight="1"/>'))
        self.assertEqual(self.cells(found), [["a", "1"], ["b", "2"]])

    def test_sheets_that_are_no_tables(self):
        chart = f'{HEAD}<chartsheet {XMLNS}/>'
        found = self.read(chart, lines(["x"]), chart, names=["Chart 1", "B", "Old"], kinds={0: "chartsheet", 2: "xlMacrosheet"})
        self.assertEqual(problems(found), [("a chart is not read", "'Chart 1'"), ("a sheet of an old kind is not read", "Old")])
        self.assertEqual([x for x, _ in shown(found)], ["heading", "heading", "paragraph", "heading"])

    def test_one_bad_sheet_does_not_take_the_others_along(self):
        found = self.read(lines(["a"]), f"{HEAD}<worksheet><sheetData>", lines(["c"]), line(2, value("A1", "x")), '<row r="1"><c r="A1"><v>1</v></c><c r="A1"><v>2</v></c></row>', '<row r="1"><c r="??"><v>1</v></c></row>', '<row r="1"><c r="XFE1"><v>1</v></c></row>', '<row r="1048577"/>')
        self.assertEqual([text for form, text in shown(found) if form == "paragraph"], ["a", "c"])
        self.assertEqual([where for _, where in problems(found)], ["Sheet2", "Sheet4", "Sheet5", "Sheet6", "Sheet7", "Sheet8"])

    def test_a_missing_sheet_is_told(self):
        data = xlsx(lines(["a"]), lines(["b"]))
        found = read_sheets(pack({k: v for k, v in unpack(data).items() if not k.endswith("sheet2.xml")}))
        self.assertEqual((problems(found), found.text), ([("a sheet is missing", "Sheet2")], "Sheet1\na\nSheet2"))

    def test_a_sheet_outside_of_the_file_is_not_opened(self):
        """The address leads to a part that exists, but the file says that it means something outside."""
        parts = unpack(xlsx(lines(["a"]), lines(["b"])))
        parts["xl/_rels/workbook.xml.rels"] = parts["xl/_rels/workbook.xml.rels"].replace(b'Target="worksheets/sheet2.xml"', b'Target="worksheets/sheet2.xml" TargetMode="External"')
        found = read_sheets(pack(parts))
        self.assertEqual((problems(found), found.text), ([("a sheet is missing", "Sheet2")], "Sheet1\na\nSheet2"))

    def test_cells_without_their_own_place_follow_each_other(self):
        found = read_sheets(xlsx("<row><c><v>1</v></c><c><v>2</v></c></row><row><c><v>3</v></c><c><v>4</v></c></row>"))
        self.assertEqual([p.where for _, _, p in found.places][1:], ["Sheet1!A1", "Sheet1!B1", "Sheet1!A2", "Sheet1!B2"])

    def test_both_kinds_of_the_format_say_the_same(self):
        data = xlsx(sheet(line(1, "Plan", "Price") + line(2, "Basic", value("B2", 5, 1)), after='<mergeCells><mergeCell ref="A4:B4"/></mergeCells>'), styles=looks("0.00"))
        same = pack({k: strict(v.decode()) if k.endswith((".xml", ".rels")) else v for k, v in unpack(data).items()})
        self.assertNotEqual(data, same)
        self.assertEqual(read_sheets(same), read_sheets(data))

    def test_the_report_of_this_product_can_be_read_back(self):
        """Another program wrote these files, so nothing here follows the habits of the test writer."""
        from kazproof.report import xlsx as writer
        rows = [[("Statement", writer.HEADER), ("Files", writer.HEADER)], [("=1+1", writer.PLAIN), (3, writer.PLAIN)], [("\u0627\u0644\u062d\u062f _x0041_", writer.PLAIN), (5, writer.PLAIN)]]
        page = writer.Sheet("All", (20, 20), rows, True)
        parts = unpack(xlsx(lines(["x"]), names=["All"], styles=writer.STYLES))
        parts["xl/worksheets/sheet1.xml"] = "".join(page.xml(True, "...")).encode()
        found = read_sheets(pack(parts))
        self.assertEqual(self.cells(found), [["Statement", "Files"], ["=1+1", "3"], ["\u0627\u0644\u062d\u062f _x0041_", "5"]])
        self.assertEqual((self.headers(found), problems(found), found.left_out), (1, [], {"headers and footers": 1}))


class FormulaTests(SheetCase):
    def test_a_formula_without_a_result_is_told_once_for_a_column(self):
        rows = line(1, "Name", "Sum", "Other") + "".join(line(n, f"r{n}", value(f"B{n}", formula="A1*2"), n) for n in range(2, 6)) + line(8, "x", value("B8", formula="A1"))
        found = self.read(rows)
        self.assertEqual(problems(found), [("4 formulas without a stored result", "Sheet1!B2:B5"), ("1 formula without a stored result", "Sheet1!B8")])
        self.assertEqual(self.cells(found)[1], ["r2", "", "2"])
        self.assertEqual(self.headers(found), 1)

    def test_a_result_that_is_empty_is_no_gap(self):
        found = self.read(line(1, "a", value("B1", "<v></v>", formula='""', t="str")))
        self.assertEqual((problems(found), shown(found)[1:]), ([], [("paragraph", "a")]))

    def test_a_program_can_say_that_its_results_are_not_final(self):
        """Some libraries store a zero for every formula and ask Excel to count anew."""
        found = self.read(line(1, 7, value("B1", 0, formula="A1*2")), book='<calcPr calcId="1" fullCalcOnLoad="1"/>')
        self.assertEqual((problems(found), self.cells(found)), ([("1 formula without a stored result", "Sheet1!B1")], [["7", ""]]))
        self.assertEqual(problems(self.read(line(1, 7, value("B1", 14, formula="A1*2")), book='<calcPr calcId="1"/>')), [])

    def test_values_of_today_are_not_read(self):
        """Tomorrow the same file shows something else."""
        rows = line(1, value("A1", 46000, formula="TODAY()"), value("B1", 1, formula="IF(NOW()>1,1,2)"), value("C1", 5, formula="TODAYS+KNOW(1)")) + '<row r="2"><c r="A2"><f t="shared" ref="A2:A3" si="0">RAND()*2</f><v>1</v></c></row><row r="3"><c r="A3"><f t="shared" si="0"/><v>1</v></c><c r="B3"><f t="shared" si="1"/><v>8</v></c></row>'
        found = self.read(rows)
        self.assertEqual(problems(found), [("3 values that change with every opening are not read", "Sheet1!A1:A3"), ("1 value that changes with every opening is not read", "Sheet1!B1")])
        self.assertEqual(found.text, "Sheet1\n\n\n5\n\n\n\n\n8\n")

    def test_new_kinds_of_values_are_told(self):
        """A picture in a cell stands in the file as an error with a pointer to somewhere else."""
        found = self.read(f'<row r="1">{value("A1", "<v>#VALUE!</v>", t="e", vm="1")}{value("B1", 5, vm="1")}{value("C1", "<v>9</v>", t="s")}</row>')
        self.assertEqual((problems(found), self.cells(found)), ([("1 value that cannot be read", "Sheet1!A1"), ("1 value that cannot be read", "Sheet1!C1")], [["", "5", ""]]))


class TableTests(SheetCase):
    def test_empty_rows_and_columns_separate_tables(self):
        rows = line(1, "Plan", "Price", None, "Limit", "Value") + line(2, "Basic", 5, None, "Files", 10) + line(3, "Pro", 9) + line(5, "Key", "Text") + line(6, "a", "b")
        found = self.read(rows)
        self.assertEqual([self.cells(found, n) for n in (1, 2, 3)], [[["Plan", "Price"], ["Basic", "5"], ["Pro", "9"]], [["Limit", "Value"], ["Files", "10"]], [["Key", "Text"], ["a", "b"]]])
        self.assertEqual([self.headers(found, n) for n in (1, 2, 3)], [1, 1, 0])

    def test_tables_side_by_side_without_an_empty_row(self):
        found = self.read(lines(["Plan", 1, None, "Other", 2], ["Basic", 3, None, "More", 4]))
        self.assertEqual([self.cells(found, n) for n in (1, 2)], [[["Plan", "1"], ["Basic", "3"]], [["Other", "2"], ["More", "4"]]])

    def test_one_column_is_a_text_and_no_table(self):
        found = self.read(lines(["First sentence."], ["Second sentence."], [], [7]))
        self.assertEqual(shown(found)[1:], [("paragraph", "First sentence."), ("paragraph", "Second sentence."), ("paragraph", "7")])

    def test_titles_and_remarks_are_no_rows(self):
        found = self.read(lines(["Prices for 2026"], ["Plan", "Price"], ["Basic", 5], ["Total", 5], ["All prices are without tax."]))
        self.assertEqual(shown(found)[1], ("paragraph", "Prices for 2026"))
        self.assertEqual(self.cells(found), [["Plan", "Price"], ["Basic", "5"], ["Total", "5"]])
        self.assertEqual(shown(found)[-1], ("paragraph", "All prices are without tax."))

    def test_a_short_last_row_and_a_free_corner_stay_in_the_table(self):
        found = self.read(lines([None, "Price"], ["Basic", 5], ["Pro", 9], ["Team"]))
        self.assertEqual((self.cells(found), self.headers(found)), ([["", "Price"], ["Basic", "5"], ["Pro", "9"], ["Team", ""]], 1))

    def test_a_row_names_the_columns_only_if_it_looks_like_it(self):
        self.assertEqual(self.headers(self.read(lines(["Plan", "Price"], ["Basic", 5]))), 1)
        self.assertEqual(self.headers(self.read(lines([ARABIC[0], ARABIC[1]], [ARABIC[2], 5]))), 1)
        self.assertEqual(self.headers(self.read(lines(["Basic", 5], ["Pro", 9]))), 0)
        self.assertEqual(self.headers(self.read(lines(["a", "b"], ["c", "d"]))), 0)
        self.assertEqual(self.headers(self.read(lines(["a", "b"], ["c", 5], ["d", "e"]))), 0)
        self.assertEqual(self.headers(self.read(lines(["Plan", "Price"]))), 0)

    def test_bold_filtered_and_declared_headers(self):
        styles = looks(fonts=("<b/>",), cells=[(0, 1)])
        self.assertEqual(self.headers(self.read(line(1, "a", "b", style=1) + line(2, "c", "d"), styles=styles)), 1)
        self.assertEqual(self.headers(self.read(line(1, "a", "b", style=1) + line(2, "c", "d", style=1), styles=styles)), 0)
        self.assertEqual(self.headers(self.read(sheet(line(1, "a", "b") + line(2, "c", "d"), after='<autoFilter ref="A1:B2"/>'))), 1)
        self.assertEqual(self.headers(self.read(sheet(line(1, "a", "b") + line(2, "c", "d"), after='<autoFilter ref="A7:B9"/>'))), 0)

    def declared(self, rows, ref, more=""):
        table = f'{HEAD}<table {XMLNS.replace("xmlns:s=", "xmlns=")} id="1" name="T" ref="{ref}"{more}/>'
        return self.read(sheet(rows, after='<tableParts count="1"><tablePart r:id="rId1"/></tableParts>'), links={0: [("rId1", "table", "../tables/table1.xml")]}, extra={"xl/tables/table1.xml": table})

    def test_a_declared_table_is_exact(self):
        rows = lines(["a", "b", "beside"], ["c", "d", "e"], ["f", "g"], [], ["h", "i"], ["below", "x"])
        found = self.declared(rows, "A1:B5")
        self.assertEqual(self.cells(found), [["a", "b"], ["c", "d"], ["f", "g"], ["h", "i"]])
        self.assertEqual((self.headers(found), [x for x in shown(found) if x[0] == "paragraph"]), (1, [("paragraph", "beside"), ("paragraph", "e")]))
        self.assertEqual(self.cells(found, 2), [["below", "x"]])
        self.assertEqual(self.headers(self.declared(lines(["a", 1], ["b", 2]), "A1:B2", ' headerRowCount="0"')), 0)
        self.assertEqual(self.cells(self.declared(lines(["Name"], ["x"]), "A1:A2")), [["Name"], ["x"]])

    def test_merged_cells_reach_into_their_neighbours(self):
        rows = line(1, "Plan", "Requests", None, "Files") + line(2, "covered", "per minute", "per day", "count") + line(3, "Basic", 10, 1000, 5) + line(4, "Pro", 20, 2000, 6)
        found = self.read(sheet(rows, after='<mergeCells><mergeCell ref="B1:C1"/><mergeCell ref="A1:A2"/></mergeCells>'))
        self.assertEqual(self.headers(found), 2)
        self.assertEqual([p.attrs["column_name"] for p in found.parts if p.attrs.get("row") == 2], ["Plan", "Requests \u203a per minute", "Requests \u203a per day", "Files \u203a count"])
        self.assertEqual(found.left_out, {"values that a merged cell covers": 1})
        self.assertEqual([p.where for _, _, p in found.places][1:3], ["Sheet1!A1:A2", "Sheet1!B1:C1"])

    def test_merged_cells_can_lose_a_hidden_part(self):
        """The text stands at the upper left. If that is hidden, Excel shows it in what is left of the cell."""
        rows = line(1, "Wide", None, "c") + line(2, 1, 2, 3)
        found = self.read(sheet(rows, '<cols><col min="1" max="1" width="9" hidden="1"/></cols>', '<mergeCells><mergeCell ref="A1:B1"/></mergeCells>'))
        self.assertEqual(self.cells(found), [["Wide", "c"], ["2", "3"]])
        found = self.read(sheet(rows, '<cols><col min="1" max="2" width="9" hidden="1"/></cols>', '<mergeCells><mergeCell ref="A1:B1"/></mergeCells>'))
        self.assertEqual(shown(found)[1:], [("paragraph", "c"), ("paragraph", "3")])

    def test_cells_far_apart_are_no_table(self):
        """Many regions that only touch at their corners would make a table of millions of empty places."""
        found = read_sheets(xlsx("".join(line(n, "x", left=n) for n in range(1, 700))))
        self.assertEqual({form for form, _ in shown(found)}, {"heading", "paragraph"})
        steps = "".join(line(n, "x", "y", left=n) for n in range(1, 700))
        found = read_sheets(xlsx(steps))
        self.assertEqual([x for x, _ in problems(found)], ["cells stand too far apart for a table, they are read one by one"])
        self.assertEqual(sum(form == "paragraph" for form, _ in shown(found)), 1398)


class BesideTests(SheetCase):
    def test_pictures_and_shapes_have_the_cell_below_them_as_a_place(self):
        found = self.read(sheet(line(1, "x"), after=WITH_DRAWING), names=["My list"], **drawing(anchor(PICTURE % ' descr="A red valve"'), anchor(PICTURE % ""), anchor(shape("Seven days", "Two lines"), 0, 9), anchor(shape("not seen", about=' hidden="1"')), anchor(shape()), anchor(PICTURE.replace("%s/>", '><a:extLst><a:ext uri="x"><adec:decorative val="1"/></a:ext></a:extLst></xdr:cNvPr>'))))
        self.assertEqual(shown(found)[2:], [("alt", "A red valve"), ("paragraph", "Seven days"), ("paragraph", "Two lines")])
        self.assertEqual([p.where for _, _, p in found.places][2:], ["'My list'!D5", "'My list'!A10 xl/drawings/drawing1.xml /twoCellAnchor[3]/sp[1]/txBody/p[1]", "'My list'!A10 xl/drawings/drawing1.xml /twoCellAnchor[3]/sp[1]/txBody/p[2]"])
        self.assertEqual(found.left_out, {"hidden pictures and shapes": 1, "shapes without a text": 1, "pictures that only decorate": 1})
        self.assertEqual(problems(found), [("a picture without an alternative text is not read", "'My list'!D5")])

    def test_groups_are_opened_and_charts_are_told(self):
        frame = lambda uri, inside="": f'<xdr:graphicFrame><xdr:nvGraphicFramePr><xdr:cNvPr id="4" name="Chart"/></xdr:nvGraphicFramePr><a:graphic><a:graphicData uri="{uri}">{inside}</a:graphicData></a:graphic></xdr:graphicFrame>'  # noqa: E731
        group = f'<xdr:grpSp><xdr:nvGrpSpPr><xdr:cNvPr id="1" name="G"/></xdr:nvGrpSpPr><xdr:grpSpPr/>{shape("Inside")}</xdr:grpSp>'
        found = self.read(sheet(line(1, "x"), after=WITH_DRAWING), **drawing(anchor(group), anchor(frame("c", '<c:chart r:id="rId9"/>'), 1, 1), anchor(frame("x"), 2, 2)))
        self.assertEqual(shown(found)[2:], [("paragraph", "Inside")])
        self.assertEqual(problems(found), [("a chart is not read", "Sheet1!B2"), ("an object on a sheet is not read", "Sheet1!C3")])

    def test_what_stands_twice_counts_once(self):
        both = f'<mc:AlternateContent><mc:Choice Requires="a14">{anchor(shape("New"))}</mc:Choice><mc:Fallback>{anchor(shape("Old"))}</mc:Fallback></mc:AlternateContent>'
        found = self.read(sheet(line(1, "x"), after=WITH_DRAWING), **drawing(both))
        self.assertEqual(shown(found)[2:], [("paragraph", "New")])
        self.assertIn("/AlternateContent[1]/Choice[1]/twoCellAnchor[1]/sp[1]", found.places[-1][2].where)
        ole = '<oleObjects><mc:AlternateContent><mc:Choice Requires="x14"><oleObject shapeId="5" r:id="rId3"/></mc:Choice><mc:Fallback><oleObject shapeId="5" r:id="rId3"/></mc:Fallback></mc:AlternateContent></oleObjects>'
        self.assertEqual(self.read(sheet(line(1, "x"), after=ole)).left_out, {"embedded objects": 1})

    def test_the_entries_of_a_diagram(self):
        points = "".join(f'<dgm:pt modelId="{n}" type="{kind}"><dgm:t><a:p><a:r><a:t>{text}</a:t></a:r></a:p></dgm:t></dgm:pt>' for n, kind, text in ((0, "doc", ""), (1, "node", "Order"), (2, "node", "Pay"), (3, "node", "By card")))
        model = f'{HEAD}<dgm:dataModel {XMLNS}><dgm:ptLst>{points}</dgm:ptLst><dgm:cxnLst>' + "".join(f'<dgm:cxn modelId="{9 + n}" srcId="{a}" destId="{b}" srcOrd="{o}"/>' for n, (a, b, o) in enumerate(((0, 2, 1), (0, 1, 0), (2, 3, 0)))) + "</dgm:cxnLst></dgm:dataModel>"
        inside = '<xdr:graphicFrame><xdr:nvGraphicFramePr><xdr:cNvPr id="4" name="D"/></xdr:nvGraphicFramePr><a:graphic><a:graphicData uri="d"><dgm:relIds r:dm="rId5"/></a:graphicData></a:graphic></xdr:graphicFrame>'
        parts = drawing(anchor(inside), extra=[("rId5", "diagramData", "../diagrams/data1.xml")])
        parts["extra"]["xl/diagrams/data1.xml"] = model
        found = self.read(sheet(line(1, "x"), after=WITH_DRAWING), **parts)
        self.assertEqual([(found.text[p.start:p.end], p.attrs["depth"]) for p in found.parts if p.form == "list_item"], [("Order", 1), ("Pay", 1), ("By card", 2)])
        self.assertEqual(found.places[-1][2].where, "Sheet1!D5 xl/diagrams/data1.xml /ptLst[1]/pt[4]/t[1]/p[1]")

    def test_comments_links_and_footers_are_counted(self):
        old = f'{HEAD}<comments {XMLNS.replace("xmlns:s=", "xmlns=")}><commentList><comment ref="A1"><text><t>secret</t></text></comment><comment ref="A2"/></commentList></comments>'
        new = f'{HEAD}<ThreadedComments xmlns="{SPACES["x9"]}"><threadedComment ref="A1" id="1"/><threadedComment ref="A1" id="2" parentId="1"/></ThreadedComments>'
        after = '<hyperlinks><hyperlink ref="A1" r:id="rId7"/><hyperlink ref="A2" location="B2"/></hyperlinks><headerFooter><oddHeader>Top</oddHeader><oddFooter>Page</oddFooter></headerFooter>'
        found = self.read(sheet(lines(["x"], ["y"]), after=after), links={0: [("rId1", "comments", "../comments1.xml"), ("rId2", "threadedComment", "../threadedComments/t1.xml"), ("rId7", "hyperlink", "https://example.invalid/", "External")]},
                          extra={"xl/comments1.xml": old, "xl/threadedComments/t1.xml": new, "xl/vbaProject.bin": b"x"})
        self.assertNotIn("secret", found.text)
        self.assertEqual((found.left_out, problems(found)), ({"comments": 3, "addresses of links": 1, "headers and footers": 1, "macros": 1}, []))


class HostileTests(SheetCase):
    def test_other_files_are_refused(self):
        for data in (b"", b"PK", pack({"a": "b"}), xlsx()):
            with self.assertRaises(Malformed):
                read_sheets(data)

    def test_sizes_are_counted_and_not_believed(self):
        data = xlsx(lines(["x" * 20, 5], ["y", 6]), styles=looks() + " " * 100_000)
        for name, limit in (("PART", 50_000), ("TOTAL", 60_000), ("TAGS", 10), ("DEPTH", 2), ("PARTS", 3)):
            before = getattr(office, name)
            setattr(office, name, limit)
            try:
                with self.assertRaises(Malformed, msg=name):
                    if any(name == x for x in ("PART", "DEPTH")):  # Only one part is lost here, and that is told.
                        self.assertTrue(read_sheets(data).problems)
                        raise Malformed("told")
                    if read_sheets(data).problems:
                        raise Malformed("told")
            finally:
                setattr(office, name, before)

    def test_the_size_of_the_texts_is_counted_before_they_are_kept(self):
        data = xlsx("".join(line(n, "x" * 90) for n in range(1, 13)))
        before, sheets.LONGEST = sheets.LONGEST, 1000
        try:
            with self.assertRaises(TooMuch):
                read_sheets(data)
        finally:
            sheets.LONGEST = before

    def test_one_long_text_in_many_cells_needs_no_memory(self):
        """A shared text of a few kilobytes can stand in a million cells. The format makes a new text of each one."""
        many = "".join(f'<row r="{n}"><c r="A{n}" t="s" s="1"><v>0</v></c></row>' for n in range(1, 3000))
        data = xlsx(many, strings=f"<si><t>{'word ' * 2000}</t></si>", styles=looks('@" x"'))
        with self.assertRaises(TooMuch):
            read_sheets(data)

    def test_many_merged_cells_cost_no_square_of_time(self):
        begin = time.perf_counter()
        rows = "".join(line(n, *["x"] * 20) for n in range(1, 1500))
        wide = "".join(f'<mergeCell ref="{sheets.letters(n % 20 + 1)}{n}:XFD1048576"/>' for n in range(1, 12_000))
        found = read_sheets(xlsx(sheet(rows, after=f"<mergeCells>{wide}</mergeCells>")))
        self.assertLess(time.perf_counter() - begin, 6)
        self.assertTrue(found.parts)
        steps = "".join(f'<mergeCell ref="{sheets.letters(120 - n)}{n + 1}:{sheets.letters(120)}120"/>' for n in range(119))
        corner = "".join(line(n + 1, *["x"] * (120 - n)) for n in range(119))
        begin = time.perf_counter()
        found = read_sheets(xlsx(sheet(corner, after=f"<mergeCells>{steps}</mergeCells>")))
        self.assertLess(int(problems(found)[0][0].split()[0]), 60)  # The rest would lie on each other, so it is read as single cells.
        self.assertLess(time.perf_counter() - begin, 6)

    def test_the_places_of_many_cells_cost_no_square_of_time(self):
        scribe = Scribe("excel", "1")
        for n in range(80_000):
            scribe.add("paragraph", [Piece("x", Place(f"A!A{n}"))])
        found = scribe.done()
        begin = time.perf_counter()
        self.assertEqual(len(found.document().blocks), 80_000)
        self.assertLess(time.perf_counter() - begin, 4)

    def test_nonsense_never_stops_the_reading(self):
        for wrong in ("", "-1", "x", "99999999999999999999", "1.5", "\u0665", "A0", "ZZZZZ1", "B2:A1"):
            before = f'<sheetFormatPr zeroHeight="{wrong}"/><cols><col min="{wrong}" max="{wrong}" hidden="1"/><col min="5" max="{wrong}" hidden="1"/></cols>'
            after = f'<autoFilter ref="{wrong}"/><mergeCells><mergeCell ref="{wrong}"/></mergeCells><hyperlinks><hyperlink ref="{wrong}" r:id="{wrong}"/></hyperlinks><drawing r:id="{wrong}"/><tableParts><tablePart r:id="{wrong}"/></tableParts>'
            for kind in ("n", "s", "b", "d", "e", "str", wrong):
                found = read_sheets(xlsx(sheet(line(1, "kept") + f'<row r="2"><c r="B2" s="{wrong}" t="{kind}"><v>{wrong}</v></c></row>', before, after), styles=looks(wrong), strings="<si><t>a</t></si>"))
                self.assertIn("kept", found.text)

    def test_damaged_files_never_escape(self):
        rows = line(1, "Plan", "Price", "From") + line(2, "Basic", value("B2", 5, 1), value("C2", 46000, 2)) + line(3, value("A3", "<v>0</v>", t="s"), value("B3", 9, 1, formula="B2+4"), value("C3", 46001.5, 2)) + line(5, "Note", hidden="1")
        page = sheet(rows, '<cols><col min="4" max="4" hidden="1" width="3"/></cols>', '<autoFilter ref="A1:C3"/><mergeCells><mergeCell ref="A5:B6"/></mergeCells>' + WITH_DRAWING)
        data = xlsx(page, styles=looks("#,##0.00", "d mmm yyyy"), strings="<si><r><rPr><b/></rPr><t>Pro</t></r></si>", **drawing(anchor(shape("Box"))))
        parts, chance = unpack(data), random.Random(2212)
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
                text = parts[name].decode()
                if kind == 1:  # Values change places.
                    pieces = text.split('"')
                    for _ in range(chance.randrange(1, 6)):
                        a, b = (chance.randrange(1, max(2, len(pieces) - 1), 2) for _ in range(2))
                        pieces[a] = pieces[b] if chance.random() < .7 else chance.choice(["", "-5", "x", "4294967296", "0", "A1:XFD1048576"])
                    text = '"'.join(pieces)
                else:  # Elements change their names.
                    names = ["row", "c", "v", "f", "is", "t", "r", "si", "cols", "col", "mergeCell", "xf", "font", "numFmt", "sheet", "xdr:sp", "xdr:from", "a:p", "drawing"]
                    a, b = chance.sample(names, 2)
                    text = re.sub(rf"(</?){a}(?=[ />])", rf"\g<1>{b}", text)
                broken = pack({**parts, name: text})
            try:
                Transcript.decode(read_sheets(broken).encode()).document()
                read += 1
            except (Malformed, TooMuch) as error:
                self.assertLess(len(str(error)), 300)
                refused += 1
        self.assertGreater(min(read, refused), 100)

    def test_formats_of_any_shape_give_an_answer(self):
        chance = random.Random(2412)
        pieces = ["0", "#", "?", ".", ",", "%", "/", "E+", ";", "[h]", "[>5]", "[$-2010401]", "[$x-,FFFF]", "y", "m", "d", "h", "s", "AM/PM", "General", "@", "\\", '"', "_", "*", "[", "]", "B2", "g", "1", "9", "\u0663", "\n", " ", "0" * 90]
        numbers = ["0", "-1", "1e308", "-1e308", "1e-300", "46000.5", "nan", "", "99999999999999999999", "2958465.999999", " 5 "]
        for _ in range(6000):
            code = "".join(chance.choice(pieces) for _ in range(chance.randrange(1, 12)))
            for number in chance.sample(numbers, 2):
                self.assertIsInstance(compiled(code).show(number, late=chance.random() < .5).text, str)
            compiled(code).words("x")


if __name__ == "__main__":
    unittest.main()
