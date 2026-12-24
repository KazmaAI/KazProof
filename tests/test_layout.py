"""From words with boxes to the blocks of a page: exact words of a program and noisy words of a recognized picture give the same text."""
from dataclasses import replace
from pathlib import Path
import random
import sys
import time
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests")]

from kazproof.extract.direction import Reader, Sign, kind, nature
from kazproof.extract.layout import REPEATED, Line, Sheet, Word, compose, leans, leftward, rows
from kazproof.extract.transcript import Scribe, Transcript
from support.setter import Page, scanned, visual, wide

KEEPS = "The backup keeps thirty copies of every file and removes the oldest one when a new copy arrives."
CHANGE = "You can change this number in the settings of the account at any time."
ARABIC = "يحتفظ النسخ الاحتياطي بعدد 30 نسخة من كل ملف، ويحذف الأقدم منها عند وصول نسخة جديدة إلى Windows 11 أو Linux."
MORE = "يمكنك تغيير هذا العدد في الإعدادات (Settings) في أي وقت، والحد هو 25% من 3 GB."
PLANS = [("Plan", "Copies", "Price"), ("Basic", "30", "5 USD"), ("Large", "100", "25 USD")]


def read(*sheets: Sheet | Page, first: int = 1) -> Transcript:
    scribe = Scribe("test", "1", unit="page")
    sheets = [x.sheet() if isinstance(x, Page) else x for x in sheets]
    compose(scribe, sheets, first)
    return scribe.done(len(sheets))


def blocks(found: Transcript) -> list[tuple[str, str]]:
    return [(p.form, found.text[p.start:p.end]) for p in found.parts]


def cells(found: Transcript, table: int = 1) -> dict[tuple[int, int], str]:
    return {(p.attrs["row"], p.attrs["column"]): found.text[p.start:p.end] for p in found.parts if p.form == "cell" and p.attrs["table"] == table}


def grid(rows: list[tuple[str, ...]]) -> dict[tuple[int, int], str]:
    return {(y, x): text for y, row in enumerate(rows) for x, text in enumerate(row)}


class Case(unittest.TestCase):
    def same(self, wanted, *pages: Page, problems: int = 0, lean: float = 0.0):
        """The page of a program and some scans of it have to give the same blocks."""
        found = read(*pages)
        self.assertEqual(blocks(found), wanted)
        self.assertEqual(len(found.problems), problems, found.problems)
        for seed in range(4):
            scan = read(*(scanned(p, 10 * seed + n, lean=lean) for n, p in enumerate(pages)))
            self.assertEqual(blocks(scan), wanted, f"scan {seed}")
            self.assertEqual(len(scan.problems), problems, scan.problems)
        return found


class ParagraphTests(Case):
    def test_lines_become_paragraphs(self):
        page = Page()
        y = page.text(f"{KEEPS} {CHANGE}", 50, 60, 300)
        page.text(f"{CHANGE} {KEEPS}", 50, y + 8, 300)
        self.same([("paragraph", f"{KEEPS} {CHANGE}"), ("paragraph", f"{CHANGE} {KEEPS}")], page)

    def test_a_page_that_was_not_laid_straight_is_read_line_by_line(self):
        page = Page()
        page.text(f"{KEEPS} {CHANGE} {KEEPS}", 50, 60, 480)
        self.same([("paragraph", f"{KEEPS} {CHANGE} {KEEPS}")], page, lean=0.012)

    def test_the_order_of_the_words_does_not_matter(self):
        page = Page()
        page.text(f"{KEEPS} {CHANGE}", 50, 60, 300)
        page.words.reverse()
        self.assertEqual(blocks(read(page)), [("paragraph", f"{KEEPS} {CHANGE}")])

    def test_a_line_ends_a_paragraph_if_the_next_word_had_room_on_it(self):
        """Many programs put no distance between paragraphs."""
        page = Page()
        y = page.text(f"{KEEPS} {CHANGE} Done.", 50, 60, 300)
        page.text(f"{CHANGE} {KEEPS}", 50, y, 300)
        self.same([("paragraph", f"{KEEPS} {CHANGE} Done."), ("paragraph", f"{CHANGE} {KEEPS}")], page)

    def test_a_word_can_hold_a_whole_line(self):
        """Some programs that recognize characters tell only lines."""
        page = Page(exact=False)
        for n, text in enumerate(("The backup keeps thirty copies of every", "file and removes the oldest one when a", "new copy arrives.")):
            page.line(text, 50, 60 + 13 * n, whole=True, confidence=70)
        page.line("Another paragraph stands below.", 50, 120, whole=True, confidence=60)
        found = read(page)
        self.assertEqual(blocks(found), [("paragraph", KEEPS), ("paragraph", "Another paragraph stands below.")])
        self.assertEqual([found.area(p.start, p.end).confidence for p in found.parts], [70, 60])

    def test_every_part_keeps_its_page_its_box_and_its_confidence(self):
        found = read(Page(), Sheet(600, 800, (Word("Keep", (10.4, 20, 40, 30.6), 10, 95), Word("30", (44, 20, 55, 31), 10, 61), Word("copies.", (59, 20, 90, 31), 10, 88))), first=7)
        self.assertEqual(found.text, "Keep 30 copies.")
        self.assertEqual([(p.page, p.box, p.confidence) for _, _, p in found.places], [(8, (10, 20, 40, 31), 95), (8, (44, 20, 55, 31), 61), (8, (59, 20, 90, 31), 88)])
        self.assertEqual(found.area(0, 15).confidence, 61)

    def test_another_box_can_be_reported(self):
        self.assertEqual(read(Sheet(9, 9, (Word("Keep", (1, 2, 3, 4), 2, place=(5, 6, 7, 8)),))).places[0][2].box, (5, 6, 7, 8))

    def test_words_that_touch_stay_together(self):
        page = Page()
        end = page.line("Use --", 50, 60)
        page.words.append(Word("days", (end, 50.5, end + 20, 62.5), 10, code=True, base=60, glued=True, drawn=("days",)))
        page.line("here.", end + 23, 60)
        found = read(page)
        self.assertEqual(found.text, "Use --days here.")
        self.assertEqual([[found.text[a:b] for a, b in p.codes] for p in found.parts], [["days"]])

    def test_a_word_without_a_size_is_measured_by_its_box(self):
        self.assertEqual(read(Sheet(600, 800, (Word("Keep", (10, 20, 40, 30), 0), Word("it", (44, 20, 55, 30), 0)))).text, "Keep it")

    def test_an_empty_page_gives_nothing(self):
        self.assertEqual(blocks(read(Sheet(600, 800, ()), Sheet(600, 800, (Word(" ", (1, 1, 2, 2), 5), Word("", (1, 1, 2, 2), 5))))), [])

    def test_code_keeps_its_lines_and_the_blanks_before_them(self):
        page = Page()
        page.text(KEEPS, 50, 60, 480)
        for n, line in enumerate(("def keep(days):", "    if days > 30:", "        return None", "", "    return days")):
            at = len(line) - len(line.lstrip())
            for word in line.split():
                page.words.append(Word(word, (50 + 6 * at, 80 + 13 * n, 50 + 6 * (at + len(word)), 92 + 13 * n), 10, code=True, base=90 + 13 * n))
                at += len(word) + 1
        page.text(KEEPS, 50, 170, 480)
        self.assertEqual(blocks(read(page)), [("paragraph", KEEPS), ("code", "def keep(days):\n    if days > 30:\n        return None\n\n    return days"), ("paragraph", KEEPS)])


class DividedWordTests(Case):
    def divided(self, *lines: str) -> Transcript:
        page = Page()
        for n, line in enumerate(lines):
            page.line(line, 50, 60 + 13 * n)
        return read(page)

    def test_a_word_that_was_divided_at_the_end_of_a_line_becomes_whole(self):
        found = self.divided("The program writes a docu-", "ment for every backup.")
        self.assertEqual((found.text, found.problems), ("The program writes a document for every backup.", ()))
        self.assertEqual([p.box for p in found.within(21, 29)], [(146, 50, 171, 62), (50, 64, 70, 76)])

    def test_a_hyphen_that_the_file_uses_elsewhere_stays(self):
        found = self.divided("The program keeps a read-", "only copy. A read-only copy is safe.")
        self.assertEqual((found.text, found.problems), ("The program keeps a read-only copy. A read-only copy is safe.", ()))

    def test_two_words_that_stand_alone_elsewhere_keep_their_hyphen(self):
        self.assertEqual(self.divided("The backup keeps a long-", "term copy, for a long time and a term.").text, "The backup keeps a long-term copy, for a long time and a term.")

    def test_names_and_numbers_keep_their_hyphen(self):
        self.assertEqual(self.divided("This needs a Wi-", "Fi network and part 12-", "34 of the kit.").text, "This needs a Wi-Fi network and part 12-34 of the kit.")

    def test_a_soft_hyphen_is_never_part_of_the_word(self):
        self.assertEqual(self.divided("The program writes a docu\u00ad", "ment here.").text, "The program writes a document here.")

    def test_a_hyphen_that_stands_apart_belongs_to_the_word_before_it(self):
        """Some programs draw it on its own, and then it is a word without a blank before it."""
        for mark, first, whole in (("\u00ad", "docu", "document"), ("-", "docu", "document"), ("-", "re", "report")):
            page = Page()
            end = page.line(f"The program writes {first}", 50, 60)
            page.words.append(Word(mark, (end, 50.5, end + 3, 62.5), 10, base=60, glued=True))
            page.line(whole[len(first):] + " for every backup.", 50, 73)
            found = read(page)
            self.assertEqual((found.text, found.problems), (f"The program writes {whole} for every backup.", ()), (mark, first))

    def test_a_hyphen_that_stands_apart_goes_on_on_the_next_page(self):
        first, second = Page(), Page()
        first.text(KEEPS, 50, 60, 480)
        end = first.line("Every backup keeps a docu", 50, 760)
        first.words.append(Word("-", (end, 750.5, end + 3, 762.5), 10, base=760, glued=True))
        second.line("ment for a year.", 50, 60)
        second.text(KEEPS, 50, 120, 480)
        self.assertEqual([text for _, text in blocks(read(first, second))], [KEEPS, "Every backup keeps a document for a year.", KEEPS])

    def test_what_cannot_be_decided_is_told(self):
        found = self.divided("The program needs a key-", "word. It is the key.")
        self.assertEqual(found.text, "The program needs a keyword. It is the key.")
        self.assertIn('"key-word" is divided', found.problems[0].detail)
        self.assertEqual((found.problems[0].place.page, found.problems[0].place.box is not None), (1, True))

    def test_a_dash_between_words_is_no_hyphen(self):
        self.assertEqual(self.divided("The backup keeps copies -", "or removes them.").text, "The backup keeps copies - or removes them.")


class HeadingTests(Case):
    def test_larger_letters_are_headings_and_the_largest_come_first(self):
        page = Page()
        page.line("A Guide to Backups", 50, 60, 24)
        y = page.text(f"{KEEPS} {CHANGE}", 50, 90, 480)
        page.line("Limits", 50, y + 14, 16)
        y = page.text(f"{KEEPS} {CHANGE}", 50, y + 34, 480)
        page.line("Places", 50, y + 14, 16)
        page.text(f"{KEEPS} {CHANGE}", 50, y + 34, 480)
        found = self.same([("heading", "A Guide to Backups"), ("paragraph", f"{KEEPS} {CHANGE}"), ("heading", "Limits"), ("paragraph", f"{KEEPS} {CHANGE}"), ("heading", "Places"), ("paragraph", f"{KEEPS} {CHANGE}")], page)
        self.assertEqual([p.attrs["level"] for p in found.parts if p.form == "heading"], [1, 2, 2])

    def test_a_heading_of_two_lines_is_one(self):
        page = Page()
        y = page.text("How to keep the copies of your files in another place", 50, 60, 300, 20)
        page.text(f"{KEEPS} {CHANGE} {KEEPS}", 50, y + 10, 300)
        self.same([("heading", "How to keep the copies of your files in another place"), ("paragraph", f"{KEEPS} {CHANGE} {KEEPS}")], page)

    def test_a_bold_line_on_its_own_is_the_lowest_heading(self):
        page = Page()
        page.line("Backups", 50, 60, 20)
        y = page.text(f"{KEEPS} {CHANGE}", 50, 90, 480)
        page.line("Limits", 50, y + 6, bold=True)
        page.text(f"{KEEPS} {CHANGE}", 50, y + 20, 480)
        self.assertEqual([(p.form, p.attrs.get("level")) for p in read(page).parts], [("heading", 1), ("paragraph", None), ("heading", 2), ("paragraph", None)])

    def test_bold_words_inside_of_a_sentence_are_no_heading(self):
        page = Page()
        end = page.line("Important:", 50, 60, bold=True)
        page.line("keep the key in another place than the copies.", end + 3, 60)
        page.text(f"{KEEPS} {CHANGE}", 50, 80, 480)
        y = page.line("Note:", 50, 120, bold=True) and 133
        page.text(f"{KEEPS} {CHANGE}", 50, y, 480)
        self.assertEqual([p.form for p in read(page).parts], ["paragraph"] * 4)

    def test_long_text_in_large_letters_is_no_heading(self):
        page = Page()
        y = page.text(f"{KEEPS} {CHANGE} {KEEPS} {CHANGE}", 50, 60, 480, 13)
        page.text(" ".join([KEEPS] * 6), 50, y + 10, 480)
        self.assertEqual([p.form for p in read(page).parts], ["paragraph", "paragraph"])

    def test_small_differences_of_recognized_letters_are_no_heading(self):
        page = Page()
        y = page.text(KEEPS, 50, 60, 480)
        y = page.text(CHANGE, 50, y + 8, 480, 11.6)
        page.text(KEEPS, 50, y + 8, 480)
        for seed in range(6):
            self.assertEqual([p.form for p in read(scanned(page, seed)).parts], ["paragraph"] * 3)

    def test_the_number_of_a_heading_stays_and_makes_no_list(self):
        pages = [Page(), Page()]
        for n, page in enumerate(pages, 1):
            page.line(f"{n}. Limits", 50, 100, 18)
            page.text(f"{KEEPS} {CHANGE}", 50, 130, 480)
        self.same([("heading", "1. Limits"), ("paragraph", f"{KEEPS} {CHANGE}"), ("heading", "2. Limits"), ("paragraph", f"{KEEPS} {CHANGE}")], *pages)


class ListTests(Case):
    def entries(self, found: Transcript) -> list[tuple]:
        first = {p.attrs["item"]: found.text[p.start:p.end].split()[0] for p in found.parts if p.form == "list_item"}
        return [(found.text[p.start:p.end], p.attrs["depth"], p.attrs.get("ordinal"), first.get(p.attrs.get("within"))) for p in found.parts if p.form == "list_item"]

    def test_marks_make_a_list_and_are_no_text(self):
        page = Page()
        y = page.text(KEEPS, 50, 60, 480) + 6
        for number, text in enumerate(("Open the settings.", f"{KEEPS} {CHANGE}", "Save the page."), 1):
            page.line(f"{number}.", 60, y)
            y = page.text(text, 75, y, 400) + 2
        for mark, x, text in (("•", 60, "Copies of files"), ("•", 60, "Copies of folders"), ("–", 80, "all of them"), ("•", 60, "Nothing else")):
            page.line(mark, x, y + 10)
            page.line(text, x + 15, y + 10)
            y += 14
        found = self.same([("paragraph", KEEPS), ("list_item", "Open the settings."), ("list_item", f"{KEEPS} {CHANGE}"), ("list_item", "Save the page."), ("list_item", "Copies of files"), ("list_item", "Copies of folders"),
                           ("list_item", "all of them"), ("list_item", "Nothing else")], page)
        self.assertEqual(self.entries(found), [("Open the settings.", 1, 1, None), (f"{KEEPS} {CHANGE}", 1, 2, None), ("Save the page.", 1, 3, None), ("Copies of files", 1, None, None), ("Copies of folders", 1, None, None),
                                               ("all of them", 2, None, "Copies"), ("Nothing else", 1, None, None)])
        lists = [p.attrs["list"] for p in found.parts if p.form == "list_item"]
        self.assertEqual([lists[0] == x for x in lists], [True, True, True, False, False, False, False])
        self.assertEqual((lists[3] == lists[4] == lists[6], lists[3] == lists[5]), (True, False))

    def test_a_list_goes_on_on_the_next_page(self):
        pages = [Page(), Page()]
        pages[0].text(KEEPS, 50, 60, 480)
        for page, first, at in ((pages[0], 1, 700), (pages[1], 3, 60)):
            for n in (first, first + 1):
                page.line(f"{n})", 60, at + 14 * (n - first))
                page.line(f"Step {'abcd'[n - 1]} of the work.", 80, at + 14 * (n - first))
        found = self.same([("paragraph", KEEPS), *(("list_item", f"Step {x} of the work.") for x in "abcd")], *pages)
        self.assertEqual([(p.attrs["ordinal"], p.attrs["list"]) for p in found.parts if p.form == "list_item"], [(1, 1), (2, 1), (3, 1), (4, 1)])

    def test_a_sentence_that_goes_on_with_a_number_makes_no_list(self):
        page = Page()
        page.text("The number of copies that the program keeps for every file on this computer is", 50, 60, 480)
        page.text("30. You can change it in the settings of the account, and then the limit becomes", 50, 73, 480)
        page.line("7. Nothing else happens.", 50, 86)
        self.assertNotIn("list_item", [p.form for p in read(page).parts])

    def test_a_dash_alone_is_not_enough(self):
        page = Page()
        page.text("The copies are safe, and the program tells you when the disk of the computer is full", 50, 60, 480)
        page.line("– or nearly full.", 50, 73)
        self.assertEqual([p.form for p in read(page).parts], ["paragraph"])

    def test_a_tick_says_something_and_stays(self):
        page = Page()
        for n, (mark, text) in enumerate((("✓", "Copies of files"), ("✗", "Copies of folders"))):
            page.line(mark, 60, 60 + 14 * n)
            page.line(text, 75, 60 + 14 * n)
        self.assertEqual(blocks(read(page)), [("list_item", "✓ Copies of files"), ("list_item", "✗ Copies of folders")])

    def test_letters_and_roman_numbers_count(self):
        page = Page()
        for n, (mark, text) in enumerate((("a)", "First point"), ("b)", "Second point"), ("c)", "Third point"))):
            page.line(mark, 60, 60 + 14 * n)
            page.line(text, 75, 60 + 14 * n)
        self.assertEqual(self.entries(read(page)), [("First point", 1, 1, None), ("Second point", 1, 2, None), ("Third point", 1, 3, None)])


class ColumnTests(Case):
    def test_columns_are_read_one_after_the_other(self):
        text = f"{KEEPS} {CHANGE} {KEEPS}"
        page = Page()
        page.line("A Guide to Backups", 50, 60, 20)
        page.text(KEEPS, 50, 90, 500)
        below = page.text(f"Left column. {text}", 50, 120, 150)
        page.text(f"Middle column. {text}", 225, 120, 150)
        page.text(f"Right column. {text}", 400, 120, 150)
        page.text(CHANGE, 50, below + 20, 500)
        self.same([("heading", "A Guide to Backups"), ("paragraph", KEEPS), ("paragraph", f"Left column. {text}"), ("paragraph", f"Middle column. {text}"), ("paragraph", f"Right column. {text}"), ("paragraph", CHANGE)], page)

    def test_a_sentence_goes_on_in_the_next_column(self):
        text = f"{KEEPS} {CHANGE} {KEEPS} {CHANGE}"
        whole = Page()
        whole.text(text, 50, 60, 220)
        page = Page()
        heights = sorted({w.base for w in whole.words})
        middle = heights[len(heights) // 2]
        page.words = [w if w.base < middle else replace(w, box=(w.box[0] + 250, w.box[1] - middle + 60, w.box[2] + 250, w.box[3] - middle + 60), base=w.base - middle + 60) for w in whole.words]
        self.same([("paragraph", text)], page)

    def test_text_at_the_two_ends_of_a_line_stays_apart(self):
        page = Page()
        page.line("Backups", 50, 60)
        page.line("May 2024", 480, 60)
        page.text(KEEPS, 50, 90, 480)
        self.same([("paragraph", "Backups"), ("paragraph", "May 2024"), ("paragraph", KEEPS)], page)

    def test_wide_blanks_of_a_stretched_line_divide_nothing(self):
        page = Page()
        for n, line in enumerate(("The backup keeps thirty", "copies of every", "file and removes the")):
            words = line.split()
            blank = (130 - sum(wide(w, 10) for w in words)) / (len(words) - 1)
            x = 50.0
            for word in words:
                x = page.line(word, x, 60 + 13 * n) + blank
        page.line("oldest one.", 50, 99)
        self.assertEqual(blocks(read(page)), [("paragraph", "The backup keeps thirty copies of every file and removes the oldest one.")])


class TableTests(Case):
    def ruled(self, rows=PLANS, xs=(50, 150, 300, 500), y=100, step=20) -> Page:
        page = Page()
        page.grid(xs, tuple(y + step * n for n in range(len(rows) + 1)))
        page.table(rows, tuple(x + 5 for x in xs[:-1]), y + 14, step)
        return page

    def test_ruling_lines_make_cells(self):
        page = self.ruled()
        page.text(KEEPS, 50, 200, 480)
        found = self.same([*(("cell", x) for row in PLANS for x in row), ("paragraph", KEEPS)], page)
        self.assertEqual(cells(found), grid(PLANS))
        self.assertEqual([p.attrs["header"] for p in found.parts[:6]], [True] * 3 + [False] * 3)

    def test_the_head_of_a_table_shows_on_which_side_it_begins(self):
        """Most letters of a list of translations can be Arabic, and it still runs to the right."""
        rows = [("Name", "Arabic"), ("Copies", "عدد النسخ الاحتياطية المحفوظة"), ("Days", "مدة الاحتفاظ بكل نسخة")]
        for head, first in ((rows[0], "Name"), (("الاسم", "النص"), "النص")):
            page = Page()
            page.text(f"{KEEPS} {CHANGE} {KEEPS}", 50, 40, 480)
            page.table([head, *rows[1:]], (55, 155), 113, 20)
            page.grid((50, 150, 400), (100, 120, 140, 160))
            self.assertEqual(cells(read(page))[0, 0], first)

    def ladder(self, rows_, xs=(55, 200, 350), top=100, step=20, lines=None) -> Page:
        """A table with lines between its rows only."""
        page = Page()
        page.table(rows_, xs, top + 14, step)
        page.rules += [(50, y - 0.25, 500, y + 0.25) for y in (lines or [top + step * n for n in range(len(rows_) + 1)])]
        return page

    def test_lines_between_the_rows_are_enough(self):
        rows_ = [*PLANS, ("Huge", "500", "80 USD")]
        self.assertEqual(cells(read(self.ladder(rows_))), grid(rows_))

    def test_the_first_and_the_last_row_can_stand_outside_of_the_lines(self):
        """Some tables have a line below the head and between the rows, and none above and below."""
        rows_ = [*PLANS, ("Huge", "500", "80 USD"), ("Most", "900", "95 USD")]
        self.assertEqual(cells(read(self.ladder(rows_, lines=[120, 140, 160, 180]))), grid(rows_))

    def test_text_between_lines_is_no_table(self):
        """Its blanks can stand below each other by chance."""
        page = Page()
        for n, (a, b) in enumerate((("Keep every", "copy here"), ("Remove", "old ones"), ("Ask", "before you go"), ("Look at", "all of them"))):
            page.line(a, 150 - wide(a, 10) - (n % 2) * 1.6, 114 + 20 * n)
            page.line(b, 155.6 - (n % 2) * 1.6, 114 + 20 * n)
        page.rules += [(50, y - 0.25, 500, y + 0.25) for y in range(100, 200, 20)]
        self.assertEqual(cells(read(page)), {})

    def test_a_sentence_above_the_lines_is_no_row(self):
        rows_ = [*PLANS, ("Huge", "500", "80 USD")]
        page = self.ladder(rows_)
        page.line("These are the plans that everybody can choose at any time.", 55, 94)
        found = read(page)
        self.assertEqual((blocks(found)[0][0], cells(found)), ("paragraph", grid(rows_)))

    def test_a_bold_head_without_a_line_below_it(self):
        rows_ = [*PLANS, ("Huge", "500", "80 USD"), ("Most", "900", "95 USD")]
        page = Page()
        page.table(rows_[:1], (55, 200, 350), 112, bold=True)
        page.table(rows_[1:], (55, 200, 350), 126, 20)
        page.rules += [(50, y - 0.25, 500, y + 0.25) for y in (99, 132, 152, 172, 192)]
        self.assertEqual(cells(read(page)), grid(rows_))

    def test_a_heading_between_two_tables_divides_them(self):
        """It has the same distance to the lines as a row, but larger letters."""
        page = Page()
        page.table(PLANS, (55, 200, 350), 114, 20)
        page.line("Prices", 55, 174, 14)
        page.table(PLANS, (55, 200, 350), 194, 20)
        page.rules += [(50, y - 0.25, 500, y + 0.25) for y in range(100, 260, 20)]
        found = read(page)
        self.assertIn("Prices", [text for form, text in blocks(found) if form != "cell"])
        self.assertEqual((cells(found), cells(found, 2)), (grid(PLANS), grid(PLANS)))

    def test_a_table_inside_of_a_cell_is_told(self):
        page = self.ruled()
        page.grid((160, 200, 240), (125, 130, 135))
        self.assertIn("do not make clear which cells belong together", " ".join(p.detail for p in read(page).problems))

    def test_words_that_reach_over_a_line_are_told(self):
        page = self.ruled()
        page.line("A_name_that_is_much_too_long", 230, 154, whole=True)
        self.assertEqual([p.detail for p in read(page).problems], ["1 word of a table reaches over the line between two cells"])

    def test_a_drawing_with_a_few_words_is_no_table(self):
        page = Page()
        page.grid(tuple(range(50, 450, 40)), tuple(range(100, 300, 20)))
        page.line("Start", 55, 114)
        page.line("End", 255, 254)
        self.assertEqual([form for form, _ in blocks(read(page))], ["paragraph"] * 2)

    def test_a_cell_read_against_its_table_is_told(self):
        """Nothing shows whether `Used by` or the name comes first."""
        rows_ = [("Name", "Note"), ("Copies", "Used by مدير النظام العام"), ("Days", "Keep them")]
        page = self.ruled(rows_, (50, 150, 500))
        found = read(page)
        self.assertEqual([p.detail for p in found.problems], ['the order of "by" and "العام" is not certain, because nothing shows on which side the text begins'])
        page = self.ruled([("Name", "Note"), ("Copies", ""), ("Days", "Keep them")], (50, 150, 500))
        page.line("Asked", 155, 134)
        page.line("هل كل الملفات محفوظة؟", 155 + wide("Asked ", 10), 134, base=1)
        self.assertIn("on which side the text begins", " ".join(p.detail for p in read(page).problems))
        page = self.ruled([("Name", "Note"), ("Copies", "Used by user مدير"), ("Days", "Keep them")], (50, 150, 500))
        self.assertEqual((read(page).problems, cells(read(page))[1, 1]), ((), "Used by user مدير"))

    def test_a_table_against_its_page_tells_its_cells(self):
        page = Page()
        page.text(f"{KEEPS} {CHANGE} {KEEPS}", 50, 40, 480)
        page.table([("النص", "الاسم"), ("مدير النظام admin", "المستخدم"), ("كل الملفات", "الصلاحيات")], (55, 305), 114, 20, base=1)
        page.grid((50, 300, 500), (100, 120, 140, 160))
        found = read(page)
        self.assertEqual(cells(found)[1, 1], "مدير النظام admin")
        self.assertEqual(len(found.problems), 1)
        self.assertIn("on which side the text begins", found.problems[0].detail)

    def test_a_cell_can_hold_several_lines_and_nothing(self):
        page = Page()
        page.grid((50, 150, 350), (100, 120, 160, 180))
        page.table([("Name", "Meaning")], (55, 155), 114)
        page.line("copies", 55, 134)
        page.text("How many copies the program keeps of every file", 155, 134, 180)
        page.line("place", 55, 174)
        self.assertEqual(cells(self.same([("cell", x) for x in ("Name", "Meaning", "copies", "How many copies the program keeps of every file", "place", "")], page)),
                         grid([("Name", "Meaning"), ("copies", "How many copies the program keeps of every file"), ("place", "")]))

    def test_merged_cells_are_known_by_the_missing_line(self):
        page = Page()
        page.rules = [(50, 100, 500, 100.5), (50, 140, 500, 140.5), (50, 160, 500, 160.5), (150, 120, 500, 120.5), (50, 100, 50.5, 160), (150, 100, 150.5, 160), (300, 120, 300.5, 160), (500, 100, 500.5, 160)]
        for text, x, y in (("Plan", 55, 124), ("Limits", 155, 114), ("Copies", 155, 134), ("Size", 305, 134), ("Basic", 55, 154), ("30", 155, 154), ("5 GB", 305, 154)):
            page.line(text, x, y)
        found = self.same([("cell", x) for x in ("Plan", "Limits", "Copies", "Size", "Basic", "30", "5 GB")], page)
        self.assertEqual([(found.text[p.start:p.end], p.attrs["column_name"]) for p in found.parts if p.attrs["row"] == 2], [("Basic", "Plan"), ("30", "Limits › Copies"), ("5 GB", "Limits › Size")])

    def test_lines_that_leave_no_rectangle_are_told(self):
        page = self.ruled()
        page.rules.remove((150 - 0.25, 100, 150 + 0.25, 160))
        page.rules += [(149.75, 100, 150.25, 140)]
        page.rules.remove((50, 139.75, 500, 140.25))
        page.rules += [(150, 139.75, 500, 140.25)]
        found = read(page)
        self.assertIn("do not make clear which cells belong together", " ".join(p.detail for p in found.problems))
        self.assertEqual(set("Plan Copies Price Basic 30 5 USD Large 100 25 USD".split()), set(found.text.split()))

    def test_a_frame_and_a_drawing_are_no_table(self):
        page = Page()
        page.grid((50, 500), (80, 130))
        page.text(KEEPS, 60, 100, 400)
        page.grid((50, 80, 110, 140, 170, 200), (300, 320, 340, 360, 380, 400))
        page.line("Start", 52, 314)
        self.assertEqual(blocks(read(page)), [("paragraph", KEEPS), ("paragraph", "Start")])

    def test_columns_without_lines_are_a_table_if_every_row_fits(self):
        page = Page()
        page.text(KEEPS, 50, 60, 480)
        page.table(PLANS, (50, 200, 350), 90)
        page.text(KEEPS, 50, 160, 480)
        found = self.same([("paragraph", KEEPS), *(("cell", x) for row in PLANS for x in row), ("paragraph", KEEPS)], page)
        self.assertEqual(cells(found), grid(PLANS))

    def test_rows_of_several_lines_are_known_by_their_distance(self):
        rows = [("Name", "Meaning", "Default"), ("copies", "How many copies the program keeps of every file that it finds", "30"), ("place", "The folder in which the copies are stored on this computer", "backup")]
        page = Page()
        y = 60.0
        for name, meaning, usual in rows:
            page.line(name, 50, y)
            page.line(usual, 400, y)
            y = page.text(meaning, 130, y, 200) + 7
        self.assertEqual(cells(self.same([("cell", x) for row in rows for x in row], page)), grid(rows))

    def test_words_that_do_not_fit_are_read_line_by_line_and_told(self):
        page = Page()
        page.table([("Name", "Meaning", "Default"), ("copies", "", "30"), ("place", "folder of", "backup"), ("", "this computer", ""), ("other", "text", "")], (50, 130, 400), 60, 13)
        found = self.same([("paragraph", x) for x in ("Name Meaning Default", "copies 30", "place folder of backup", "this computer", "other text")], page, problems=1)
        self.assertIn("not every row fits", found.problems[0].detail)
        self.assertEqual((found.problems[0].place.page, found.problems[0].place.box), (1, (50, 50, 435, 114)))

    def test_a_name_over_two_columns_is_not_read_as_one_column(self):
        page = Page()
        page.table([("Plan", "", "Limits"), ("Basic", "30", "5 GB"), ("Large", "100", "25 GB"), ("Huge", "300", "55 GB")], (50, 200, 260), 60)
        page.words[1] = replace(page.words[1], box=(200, *page.words[1].box[1:]))
        page.text(KEEPS, 50, 140, 480)
        found = read(page)
        self.assertEqual([p.form for p in found.parts], ["paragraph"] * 5)
        self.assertIn("not every row fits", found.problems[0].detail)

    def test_a_table_goes_on_on_the_next_page_and_its_head_is_read_once(self):
        for right in (False, True):
            rows = [("الخطة", "النسخ", "السعر"), ("أساسية", "30", "5"), ("كبيرة", "100", "25"), ("ضخمة", "300", "55"), ("خاصة", "1000", "75")] if right else [*PLANS, ("Huge", "300", "55 USD"), ("Special", "1000", "75 USD")]
            xs = (545, 395, 195) if right else (50, 200, 400)
            text = ARABIC if right else KEEPS
            one, two = Page(right=right), Page(right=right)
            one.text(text, xs[0], 60, 480)
            one.table(rows[:3], xs, 700)
            y = two.table([rows[0], *rows[3:]], xs, 60)
            two.text(text, xs[0], y + 10, 480)
            found = self.same([("paragraph", text), *(("cell", x) for row in rows for x in row), ("paragraph", text)], one, two)
            self.assertEqual(cells(found), grid(rows))
            self.assertEqual(found.left_out, {"heads of tables repeated on the next page": 1})
            self.assertEqual(found.area(*next((p.start, p.end) for p in found.parts if p.attrs.get("row") == 3)).page, 2)

    def test_a_table_with_another_head_is_another_table(self):
        one, two = Page(), Page()
        one.table(PLANS[:1], (50, 200, 400), 700, bold=True)
        one.table(PLANS[1:], (50, 200, 400), 716)
        two.table([("Place", "Files", "Limit")], (50, 200, 400), 60, bold=True)
        two.table([("Disk", "10", "20 GB")], (50, 200, 400), 76)
        two.table([("Cloud", "10", "20 GB")], (50, 200, 400), 92)
        self.assertEqual(cells(read(one, two), 2)[0, 0], "Place")

    def test_a_table_without_a_repeated_head_goes_on_and_is_told(self):
        one, two = Page(), Page()
        one.table(PLANS, (50, 200, 400), 700)
        two.table([("Huge", "300", "55 USD"), ("Special", "1000", "75 USD"), ("Small", "3", "1 USD")], (50, 200, 400), 60)
        found = read(one, two)
        self.assertEqual(cells(found)[3, 0], "Huge")
        self.assertIn("its head is not repeated", found.problems[0].detail)

    def test_the_first_column_names_the_rows_if_only_it_is_bold(self):
        page = Page()
        for n, (name, value) in enumerate((("Copies", "30"), ("Price", "5 USD"), ("Place", "Cloud"))):
            page.line(name, 50, 60 + 16 * n, bold=True)
            page.line(value, 200, 60 + 16 * n)
        self.assertEqual([p.attrs["header"] for p in read(page).parts], [False] * 6)

    def test_a_caption_belongs_to_the_table_beside_it(self):
        for text, right in (("Table 2: Limits of each plan", False), ("جدول 2: حدود كل خطة", True)):
            page = Page(right=right)
            x = 545 if right else 50
            page.text(ARABIC if right else KEEPS, x, 60, 480)
            page.line(text, x, 120)
            page.table(PLANS, (545, 395, 195) if right else (50, 200, 400), 138)
            found = read(page)
            self.assertEqual([(p.form, p.attrs.get("table"), found.text[p.start:p.end]) for p in found.parts][1], ("caption", 1, text))

    def test_a_line_of_dots_leads_to_a_number(self):
        page = Page()
        for n, (text, number) in enumerate((("Backups", "3"), ("Settings of the account", "12"), ("Limits", "20"))):
            end = page.line(text, 50, 60 + 14 * n)
            page.line("." * int((500 - end) / 2.8 - 2), end + 3, 60 + 14 * n)
            page.line(number, 510, 60 + 14 * n)
        self.assertEqual(self.same([("paragraph", "Backups 3"), ("paragraph", "Settings of the account 12"), ("paragraph", "Limits 20")], page).left_out, {"lines of dots before the number of a page": 3})


class PageTests(Case):
    def pages(self, count: int, right: bool = False, **more) -> list[Page]:
        found = []
        for n in range(1, count + 1):
            page = Page(right=right)
            x = 545 if right else 50
            page.line("دليل النسخ" if right else "Guide to backups", x, 30, 8)
            page.line(f"صفحة {n} من {count}" if right else f"Page {n} of {count}", x - 200 if right else 300, 810, 8)
            page.text(f"{ARABIC if right else KEEPS}", x, 150, 480)
            page.line(["First", "Second", "Third", "Fourth"][n - 1], 50, 220)
            found.append(page)
        return found

    def test_what_repeats_on_every_page_is_left_out_and_counted(self):
        for right in (False, True):
            for count in (2, 3):
                found = self.same([x for n in range(count) for x in (("paragraph", ARABIC if right else KEEPS), ("paragraph", ["First", "Second", "Third"][n]))], *self.pages(count, right))
                self.assertEqual(found.left_out, {REPEATED: 2 * count})

    def test_one_page_says_nothing_about_repetition(self):
        self.assertEqual(blocks(read(*self.pages(1))), [("paragraph", "Guide to backups"), ("paragraph", KEEPS), ("paragraph", "First"), ("paragraph", "Page 1 of 1")])

    def test_the_edge_that_lines_share_tells_the_direction_of_a_page(self):
        def lines(*spans, own="ملف", code=False):
            return [[Word(own if n % 3 == 0 else "copy", (a, 10 * n, (a + b) / 2 - 2, 10 * n + 9), 9, base=10 * n), Word("backups", ((a + b) / 2, 10 * n, b, 10 * n + 9), 9, base=10 * n, code=code)] for n, (a, b) in enumerate(spans)]
        begin, end, even = ((50, 400), (50, 300), (50, 350), (50, 420)), ((50, 400), (90, 400), (70, 400), (120, 400)), ((50, 400),) * 4
        self.assertEqual([leftward(lines(*x)) for x in (begin, end, even)], [False, True, None])
        many = [[Word("letters", (0, 0, 5, 5), 9, base=0) for _ in range(9)]]
        self.assertEqual([leftward(lines(*x) + many) for x in (begin, end, even)], [False, None, None])  # Hardly any letter runs to the left.
        self.assertEqual([leftward(lines(*x, own="كل الملفات المحفوظة في النظام")) for x in (begin, end, even)], [False, True, True])
        self.assertTrue(leftward([[Word("نسخة", (50, 10 * n, 90 + 9 * n, 10 * n + 9), 9, base=10 * n)] for n in range(4)]))  # Every letter does.
        self.assertTrue(leftward(lines(*begin, own="نسخة", code=True)[:1]))
        self.assertFalse(leftward([[Word("copy", (0, 0, 5, 5), 9, base=0)]]))

    def test_a_page_that_tells_no_direction_follows_what_is_around_it(self):
        page = Page()
        page.grid((50, 250, 450), (100, 120, 140, 160))
        page.table([("Windows", "Linux"), ("Android", "Linux"), ("ملف", "Linux")], (55, 255), 114, 20)
        for around, first in ((False, "Windows"), (True, "Linux")):
            self.assertEqual(cells(read(replace(page.sheet(), around=around)))[0, 0], first)

    def test_lines_that_differ_in_more_than_the_page_stay(self):
        pages = self.pages(3)
        for page, amount in zip(pages, (17, 90, 41)):
            page.line(f"Copies: {amount}", 50, 790, 8)
        text = read(*pages).text
        self.assertEqual([x in text for x in ("Copies: 17", "Copies: 90", "Copies: 41", "Page 2")], [True, True, True, False])

    def test_a_line_that_belongs_to_the_text_below_stays(self):
        """The head of a table is repeated on every page, but it names the columns of that page."""
        pages = []
        for n in range(3):
            page = Page()
            page.table([("Plan of the year", "Price"), (f"Basic {n}", "5 USD"), ("Large", "25 USD"), ("Huge", "55 USD")], (50, 300), 60, 14)
            page.text(f"{'First Second Third'.split()[n]} page. {KEEPS}", 50, 300, 480)
            pages.append(page)
        self.assertEqual(read(*pages).text.count("Plan of the year"), 3)

    def test_a_sentence_goes_on_on_the_next_page(self):
        for right, text in ((False, f"{KEEPS} {CHANGE} It also tells you when the disk of the computer is almost full."), (True, f"{ARABIC} {MORE} {ARABIC}")):
            whole = Page(right=right)
            whole.text(text, 545 if right else 50, 60, 300)
            for at in sorted({w.base for w in whole.words})[1 + right:]:
                if any(w.base < at and w.text.endswith(".") and not any(o.base == w.base and (o.box[0] < w.box[0]) == right and o is not w for o in whole.words) for w in whole.words):
                    continue
                one, two = Page(right=right), Page(right=right)
                one.words = [replace(w, box=(w.box[0], w.box[1] + 600, w.box[2], w.box[3] + 600), base=w.base + 600) for w in whole.words if w.base < at]
                two.words = [replace(w, box=(w.box[0], w.box[1] - at + 60, w.box[2], w.box[3] - at + 60), base=w.base - at + 60) for w in whole.words if w.base >= at]
                found = read(one, two)
                self.assertEqual(blocks(found), [("paragraph", text)], at)
                self.assertIn("page 2 box", found.area(0, len(text)).pointer)

    def test_a_paragraph_that_ended_does_not_go_on(self):
        one, two = Page(), Page()
        one.text(KEEPS, 50, 700, 480)
        two.text(CHANGE, 50, 60, 480)
        self.same([("paragraph", KEEPS), ("paragraph", CHANGE)], one, two)
        one, two = Page(), Page()
        one.text(f"{KEEPS} {CHANGE}", 50, 680, 480)
        one.line("The end of the first part", 50, 730)
        two.text(CHANGE, 50, 60, 480)
        self.same([("paragraph", f"{KEEPS} {CHANGE}"), ("paragraph", "The end of the first part"), ("paragraph", CHANGE)], one, two)

    def test_a_footnote_is_known_by_its_mark_and_its_letters(self):
        page = Page()
        end = page.line("The limit is 30", 50, 60)
        page.words.append(Word("1", (end, 48, end + 3.3, 56), 6, base=56, glued=True, drawn=("1",)))
        page.line("copies for each file.", end + 7, 60)
        page.text(KEEPS, 50, 80, 480)
        page.words.append(Word("1", (50, 742, 53, 749), 5, base=748, drawn=("1",)))
        page.line("Only for files below 5 GB.", 55, 750, 8)
        found = read(page)
        self.assertEqual(blocks(found), [("paragraph", "The limit is 30¹ copies for each file."), ("paragraph", KEEPS), ("footnote", "Only for files below 5 GB.")])
        self.assertEqual(found.parts[2].attrs["note"], "1")

    def test_a_raised_number_is_never_part_of_the_number_before_it(self):
        """In a recognized picture only the box shows it."""
        words = (Word("Keep", (50, 60, 90, 80), 24, 90), Word("30", (96, 60, 116, 80), 24, 90), Word("1", (119, 57, 125, 68), 24, 90), Word("copies.", (132, 60, 190, 80), 24, 90))
        self.assertEqual(read(Sheet(600, 800, words)).text, "Keep 30 ¹ copies.")

    def test_pictures_are_counted(self):
        self.assertEqual(read(Sheet(600, 800, (), (), ((1, 1, 50, 50), (60, 60, 90, 90)))).left_out, {"pictures without a description": 2})


class ArabicTests(Case):
    def test_mixed_lines_are_read_in_their_order(self):
        page = Page(right=True)
        y = page.text(f"{ARABIC} {MORE}", 545, 60, 480)
        page.text(f"{MORE} {ARABIC}", 545, y + 8, 220)
        self.same([("paragraph", f"{ARABIC} {MORE}"), ("paragraph", f"{MORE} {ARABIC}")], page)

    def test_columns_and_tables_begin_on_the_right(self):
        text = f"{ARABIC} {MORE} {ARABIC}"
        page = Page(right=True)
        page.line("النسخ الاحتياطي", 545, 60, 20)
        below = page.text(f"العمود الأول. {text}", 545, 90, 220)
        page.text(f"العمود الثاني. {text}", 295, 90, 220)
        rows = [("الخطة", "النسخ", "السعر"), ("أساسية", "30", "5 USD"), ("Windows 11", "100", "3 GB")]
        page.table(rows, (545, 395, 245), below + 20)
        found = self.same([("heading", "النسخ الاحتياطي"), ("paragraph", f"العمود الأول. {text}"), ("paragraph", f"العمود الثاني. {text}"), *(("cell", x) for row in rows for x in row)], page)
        self.assertEqual(cells(found), grid(rows))

    def test_lists_begin_on_the_right(self):
        page = Page(right=True)
        y = 60.0
        for mark, text in (("1.", ARABIC), ("2.", MORE), ("•", "ملفات العمل"), ("•", "كل المجلدات")):
            page.line(mark, 535, y)
            y = page.text(text, 520, y, 440) + 3
        found = self.same([("list_item", ARABIC), ("list_item", MORE), ("list_item", "ملفات العمل"), ("list_item", "كل المجلدات")], page)
        self.assertEqual([p.attrs.get("ordinal") for p in found.parts], [1, 2, None, None])

    def test_an_arabic_name_inside_of_an_english_sentence(self):
        page = Page()
        text = "The word نسخة احتياطية 30 means a copy, and (إعدادات) means settings."
        page.text(text, 50, 60, 480)
        page.text(KEEPS, 50, 80, 480)
        self.assertEqual(blocks(read(page))[0], ("paragraph", text))

    def test_the_order_of_a_name_and_a_number_is_told_if_nothing_shows_it(self):
        page = Page(right=True, exact=False)
        page.line("يعمل البرنامج مع RS 232 فقط", 545, 60)
        found = read(page)
        self.assertEqual(found.text, "يعمل البرنامج مع RS 232 فقط")
        self.assertIn('the order of "RS" and "232" is not certain', found.problems[0].detail)
        page = Page(right=True)
        page.line("يعمل البرنامج مع RS 232 فقط", 545, 60)
        self.assertEqual((read(page).text, read(page).problems), (found.text, ()))

    def side(self, text: str, base: int, right: bool, width: float = 480, **more) -> bool:
        page = Page(right=bool(base))
        page.text(text, 545 if base else 50, 60, width, **more)
        return leans([Line(row) for row in rows(page.words)], right)

    def test_a_comma_shows_to_which_side_a_mixed_line_runs(self):
        """Where the direction changes, it hugs the word before it, whatever most letters are."""
        self.assertTrue(self.side("افتح القائمة، Settings Backup Options Advanced Restore", 1, False))
        self.assertFalse(self.side("مدير النظام, admin and مالك المنتج الرئيسي", 0, True))

    def test_code_with_arabic_brackets_runs_to_the_left(self):
        """Seen from the left, the pair is closed before it is opened."""
        self.assertTrue(self.side("(ملف) backup.run", 1, True, code=True))
        self.assertFalse(self.side("backup.run (ملف)", 0, True, code=True))

    def test_commas_of_foreign_words(self):
        """They stand at the end of a word, and this is its left end if every word was set on its own."""
        def names(drawn: tuple[str, ...]) -> bool:
            words = [Word(x.strip(","), (50 + 60 * n, 50, 100 + 60 * n, 62), 10, base=60, drawn=(x,)) for n, x in enumerate(drawn)]
            return leans([Line(words)], True)
        many = ("Alpha", "Bravo", "Delta", "Echo", "Golf", "Hotel", "India")
        self.assertTrue(names((many[0], *("," + x for x in many[1:]))))
        self.assertFalse(names(tuple(x + "," for x in many)))

    def test_a_sign_alone_ends_no_sentence(self):
        page = Page()
        page.words = [Word(x[::-1], (50 + 60 * n, 50, 100 + 60 * n, 62), 10, base=60, drawn=(x,)) for n, x in enumerate(("ةمئاقلا", "حتفا", ":"))]
        self.assertTrue(leans([Line(page.words)], False))

    def test_the_marks_of_a_quotation_can_run_against_its_text(self):
        page = Page(right=True)
        y = page.text(f"{ARABIC} {MORE}", 545, 60, 480) + 10
        at = 300.0
        for text, drawn in (("«The", ("»The",)), ("word", ("word",)), ("ملف", ("فلم",)), ("means", ("means",)), ("one", ("one",)), ("file.»", ("file.", "«"))):
            size = wide(text, 10)
            page.words.append(Word(text, (at, y - 9.5, at + size, y + 2.5), 10, base=y, drawn=drawn))
            at += size + 3
        self.assertEqual(blocks(read(page))[-1][1], "«The word ملف means one file.»")

    def test_english_paragraphs_of_an_arabic_page_run_to_the_right(self):
        page = Page(right=True)
        y = page.text(f"{ARABIC} {MORE}", 545, 60, 480)
        page.text(f"{KEEPS} It needs 3 GB of space.", 82, y + 10, 460, base=0)
        self.assertEqual(blocks(read(page)), [("paragraph", f"{ARABIC} {MORE}"), ("paragraph", f"{KEEPS} It needs 3 GB of space.")])


class DirectionTests(unittest.TestCase):
    """Annex 9 of Unicode says how a text stands on paper, and the way back has to end where it began."""

    WORDS = ("نسخة", "يوم", "الحد", "عدد،", "تلقائي.", "بين", "30", "25%", "2024-05-12", "10:30", "1,250.75", "5", "100", "٣٠", "٥٫٥", "-5", "+3", "GB", "API", "Windows", "v2.1", "Linux", "a/b", "(REST)", "(6.8)", "(الإصدار 6.8)", "(وليس 10)", "«الاحتفاظ»")

    def read(self, text: str, base: int, how: str) -> tuple[str, list[int]]:
        signs: list[Sign] = []
        part, last = 0, None
        for n, (i, level) in enumerate(visual(text, base)):
            part += level != last
            last = level
            signs.append(Sign(text[i], kind(text[i]), n, part if how == "drawn" else 0))
        reader = Reader(signs)
        found, _ = reader.left(0, len(signs), "R") if base else reader.right(0, len(signs))
        return "".join(s.text for s in found), reader.unsure

    def test_every_arabic_line_is_read_as_it_was_written_if_the_drawing_shows_the_parts(self):
        chance = random.Random(11)
        for _ in range(1500):
            text = " ".join(chance.choice(self.WORDS) for _ in range(chance.randint(2, 8)))
            self.assertEqual(self.read(text, 1, "drawn"), (text, []))

    def test_whole_words_are_read_as_written_or_told(self):
        """Without parts, two texts can look the same. Then the place is named."""
        chance = random.Random(12)
        words = ("نسخة", "يوم", "الحد", "عدد،", "تلقائي.", "بين", "30", "25%", "2024-05-12", "10:30", "5", "API", "v2.1")
        same = 0
        for _ in range(1500):
            text = " ".join(chance.choice(words) for _ in range(chance.randint(2, 6)))
            groups: list[list[int]] = [[]]
            for i, _level in visual(text, 1):
                if text[i] == " ":
                    groups.append([])
                else:
                    groups[-1].append(i)
            signs: list[Sign] = []
            for n, group in enumerate(groups):
                said = "".join(text[i] for i in sorted(group))
                signs += [Sign(" ", "WS", n)] * bool(n) + [Sign(said, nature(said), n, 0, True)]
            reader = Reader(signs)
            found = "".join(s.text for s in reader.left(0, len(signs), "R")[0])
            self.assertEqual(sorted(found.split()), sorted(text.split()))
            self.assertTrue(found == text or reader.unsure, (text, found))
            same += found == text
        self.assertGreater(same, 1200)

    def test_sentences(self):
        for text in ("يحتفظ بعدد 30 نسخة، وليس 25% فقط.", "الحد هو 3 GB في الإصدار 6.8 (الأخير).", "افتح Settings > Backup ثم اختر «نعم».", "من 2024-05-12 حتى 10:30", "اتصل بالرقم 0800-123-456 الآن", "السعر ٣٠ دينارا (٢٥٪ أقل)"):
            self.assertEqual(self.read(text, 1, "drawn")[0], text)
        for text in ("The word نسخة means copy.", "Use (إعدادات) for settings, or 30 of them.", "It costs 30 دينار today"):
            self.assertEqual(self.read(text, 0, "drawn")[0], text)

    def test_a_known_unit_follows_its_number(self):
        for text in ("الحد هو 3 GB فقط", "الحد 25 USD شهريا", "بعد 30 ms تماما"):
            self.assertEqual(self.read(text, 1, "nothing"), (text, []))
        self.assertEqual(self.read("مع Windows 11 فقط", 1, "nothing"), ("مع Windows 11 فقط", []))
        self.assertEqual(self.read("مع RS 232 فقط", 1, "nothing")[1] != [], True)

    def line(self, drawn: str, right: bool, come: bool = False, onward: bool = False, go: int = 0) -> tuple[str, set[str]]:
        """A line as it stands on paper from left to right, and the words whose order is told as not certain. Without a `go`, the way in which it was drawn is not known."""
        words = drawn.split(" ")
        signs = [Sign(x, kind(x), n, go) for n, word in enumerate(words) for x in (" " * bool(n) + word)]
        reader = Reader(signs)
        found, _ = reader.left(0, len(signs), "L" if come else "R", onward) if right else reader.right(0, len(signs), come, onward)
        reader.unsure += reader.doubt(found, right, come, onward)
        return "".join(s.text for s in found), {words[k] for k in reader.unsure}

    def test_signs_that_belong_to_a_number_or_a_name(self):
        for drawn, text in (("طقف %25 دحلا", "الحد 25% فقط"), ("99.5% فلملا", "الملف 99.5%"), ("مويلا -5 ةرارحلا", "الحرارة -5 اليوم"), ("طقف --force لمعتسا", "استعمل --force فقط"),
                            ("Save )API صنلا( Open", "Open (النص API) Save"), ("»Open« »Save« رتخا", "اختر «Save» «Open»")):
            self.assertEqual(self.line(drawn, True)[0], text)
        self.assertEqual(self.line("»Save« ةحيحصلا ةميقلا", True, onward=True), ("القيمة الصحيحة «Save»", set()))

    def test_a_word_that_stands_before_its_number_is_certain(self):
        """`version 2` and `2 version` look the same in such a line, and nobody writes the second."""
        self.assertEqual(self.line("version 2 لمعتسا", True), ("استعمل version 2", set()))
        self.assertEqual(self.line("page 2 لمعتسا", True)[1], {"page", "2"})

    def test_words_to_the_left_keep_their_signs_in_a_line_to_the_right(self):
        for drawn, text in (("He said .معن Then", "He said نعم. Then"), ("See )مهم( صن now", "See نص (مهم) now")):
            self.assertEqual(self.line(drawn, False)[0], text)

    def test_a_passage_that_goes_on_keeps_the_signs_at_the_ends_of_its_lines(self):
        self.assertEqual(self.line("(see page 3 :لاق", True, onward=True)[0], "قال: (see page 3")
        self.assertEqual(self.line("(see page 3 :لاق", True)[0], "قال: see page 3(")
        self.assertEqual(self.line("He said معن«", False, onward=True)[0], "He said «نعم")
        self.assertEqual(self.line("He said معن 30", False, onward=True)[0], "He said 30 نعم")

    def test_a_sign_at_the_wrong_word_is_told(self):
        for drawn, right, word in (("Every copy (not فلملا يف", True, "(not"), ("Every copy فلملا يف", True, ""), ("Every copy is kept« ذنم", False, "kept«"), ("10 سيلو( :Note", False, "سيلو("), ("The copy 30 ةخسن", False, "")):
            told = self.line(drawn, right)[1]
            self.assertEqual(word in told if word else not told or drawn.startswith("The"), True, (drawn, told))

    def test_an_arabic_comma_never_begins_a_foreign_word(self):
        """A path that is broken in an Arabic list: its last line holds only the path and the comma behind it."""
        self.assertEqual(self.line("،loans/fees.md", True, come=True), ("loans/fees.md،", set()))
        self.assertEqual(self.line("،Save as", True, come=True), ("Save as،", set()))
        self.assertEqual(self.line(",loans/fees.md", True, come=True)[0], ",loans/fees.md")

    def test_two_passages_beside_each_other_are_told(self):
        """An Arabic line with `Save : Open` can mean either order. Signs inside of a name and between numbers divide nothing."""
        self.assertEqual(self.line("Save : Open فلملا يف", True)[1], {"Save", "Open"})
        for drawn in ("Settings > Backups فلملا يف", "20 - 10 نيب", "a/b فلملا يف"):
            self.assertEqual(self.line(drawn, True)[1], set(), drawn)
        self.assertEqual(self.line("Open مسقلا : فلملا now", False)[1], {"مسقلا", "فلملا"})

    def test_a_sign_alone_at_the_end_of_a_line_is_told(self):
        """It can belong to the passage that goes on, or stand beside it."""
        for drawn, right, come, onward in (("Settings > فلملا يف", True, False, True), ("- Open Settings", True, True, False), (": مسقلا عجار", False, True, False), ("مسقلا عجار :", False, True, False)):
            self.assertTrue(self.line(drawn, right, come, onward)[1], drawn)
            self.assertEqual(self.line(drawn.replace(" >", "").replace("- ", "").replace(": ", "").replace(" :", ""), right, come, onward)[1], set(), drawn)
        self.assertEqual(self.line("Settings > فلملا يف", True)[1], set())
        self.assertTrue(self.line("- Open Settings", True, come=True, go=1)[1])

    def test_lines_whose_parts_were_drawn_apart_are_not_doubted(self):
        chance = random.Random(13)
        for _ in range(300):
            text = " ".join(chance.choice(self.WORDS) for _ in range(chance.randint(2, 8)))
            signs: list[Sign] = []
            part, last = 0, None
            for n, (i, level) in enumerate(visual(text, 1)):
                part += level != last
                last = level
                signs.append(Sign(text[i], kind(text[i]), n, part))
            reader = Reader(signs)
            self.assertEqual(reader.doubt(reader.left(0, len(signs), "R")[0], True, False, False), [], text)
        whole = [Sign("Save", "L", 0, 0, True), Sign(" ", "WS", 1), Sign(":", "CS", 1, 0, True), Sign(" ", "WS", 2), Sign("Open", "L", 2, 0, True)]
        self.assertEqual(Reader(whole).doubt(whole, False, True, True), [])

    def test_brackets_that_only_show_their_shape_are_turned(self):
        text = "الحد (وليس 10) هنا"
        signs = [Sign({"(": ")", ")": "("}.get(text[i], text[i]) if level % 2 else text[i], kind(text[i]), n, 0) for n, (i, level) in enumerate(visual(text, 1))]
        self.assertEqual("".join(s.text for s in Reader(signs, turned=True).left(0, len(signs), "R")[0]), text)


class HostileTests(unittest.TestCase):
    """Boxes can come from any file. Nothing may take long, and nothing may break."""

    def test_many_words_and_lines_in_any_place(self):
        chance = random.Random(3)

        def word(text: str, wide_: float, **more) -> Word:
            x, y = chance.random() * wide_, chance.random() * 800
            return Word(text, (x, y, x + 20, y + 10), more.pop("size", 10), **more)
        many = 4000
        rules = tuple((x, 0, x + 0.5, 800) for x in range(0, 6000, 2)) + tuple((0, y / 2, 600, y / 2 + 0.5) for y in range(1600))
        sheets = {
            "one place": Sheet(600, 800, tuple(Word("a", (10, 10, 20, 20), 10, 50) for _ in range(many))),
            "everywhere": Sheet(600, 800, tuple(word("word", 600, confidence=50) for _ in range(many))),
            "every size": Sheet(600, 800, tuple(word("word", 600, size=chance.random() * 40, base=chance.random() * 800) for _ in range(many))),
            "one line": Sheet(600, 800, tuple(Word("(كلمة" if n % 3 else "ab 1", (n, 10, n + 1, 20), 10, base=18) for n in range(many))),
            "marks": Sheet(600, 800, tuple(Word(x, (10 + 20 * k, n, 28 + 20 * k, n + 0.8), 1, base=n + 0.8) for n in range(many // 2) for k, x in enumerate("•b"))),
            "rules": Sheet(6000, 800, tuple(word("a", 6000, base=5) for _ in range(many)), rules),
            "nothing": Sheet(0, 0, (Word("a", (0, 0, 0, 0), 0), Word("b", (5, 5, -5, -5), -3), Word("c", (0, 0, 0, 0), 1e-9))),
        }
        for name, sheet in sheets.items():
            begun = time.perf_counter()
            found = read(sheet)
            self.assertLess(time.perf_counter() - begun, 5, name)
            self.assertGreaterEqual(len(found.text.split()), sum(w.text != "•" for w in sheet.words), name)

    def test_any_words_give_every_word_back(self):
        """Nothing is lost silently, whatever stands on the page."""
        chance = random.Random(4)
        texts = ("Keep", "30", "copies.", "نسخة", "عدد،", "(6.8)", "•", "1.", "2.", "a)", "-", "GB", "Table 1", "wait-", "it", "✓", "....", "³")
        for _ in range(250):
            right = chance.random() < 0.5
            words = []
            for _ in range(chance.randint(1, 60)):
                size = chance.choice((8, 10, 10, 10, 18))
                x, y, text = chance.randrange(0, 500, 25), chance.randrange(20, 800, 13), chance.choice(texts)
                exact = {"base": y, "drawn": (text[::-1] if right else text,)} if chance.random() < 0.5 else {"confidence": 80}
                words.append(Word(text, (x, y - size, x + wide(text, size), y + 2), size, bold=chance.random() < 0.2, code=chance.random() < 0.1, **exact))
            rules = [(x, y, x + 200, y + 0.5) for x, y in ((chance.randrange(0, 400, 50), chance.randrange(0, 800, 26)) for _ in range(6))] + [(x, y, x + 0.5, y + 100) for x, y in ((chance.randrange(0, 400, 50), chance.randrange(0, 800, 26)) for _ in range(6))]
            found = read(Sheet(600, 800, tuple(words), tuple(rules)))
            said = "".join(x for x in found.text if x.isalnum())
            self.assertGreaterEqual(sorted(said).count("K"), sum(w.text == "Keep" for w in words))
            self.assertEqual(Transcript.decode(found.encode()), found)


if __name__ == "__main__":
    unittest.main()
