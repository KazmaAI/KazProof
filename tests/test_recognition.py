"""Pictures of pages: hOCR, which program may recognize them, what stays when it may not any more, and what is told if it fails."""
from __future__ import annotations

import json
from pathlib import Path
import re
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests")]

from kazproof.app.capture import current_view
from kazproof.domain.errors import InvalidInput, NotPermitted
from kazproof.extract import documents
from kazproof.extract.hocr import read_hocr, read_sheets
from kazproof.extract.layout import Sheet, Word, rows
from kazproof.extract.scans import Unrecognized
from kazproof.extract.structured import Malformed
from kazproof.permissions import load_permissions
from kazproof.project import load_project
from kazproof.sources.manifest import Manifest, content_entry
from kazproof.sources.transcripts import attach
from kazproof.storage.store import Store
from support import paper as pdf
from support.project import ProjectCase, source_toml

HOCR = """<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE html PUBLIC "-//W3C//DTD XHTML 1.0 Transitional//EN" "http://www.w3.org/TR/xhtml1/DTD/xhtml1-transitional.dtd">
<html xmlns="http://www.w3.org/1999/xhtml"><head><title></title><meta name="ocr-system" content="invented" /></head><body>
<div class='ocr_page' id='page_1' title='image "a; bbox 1 1 2 2; b.png"; bbox 0 0 900 600; ppageno 0'>
 <div class='ocr_photo' title="bbox 10 300 200 400"></div><div class='ocr_separator' title="bbox 10 290 800 292"></div>
 <p class='ocr_par'><span class='ocr_line' title="bbox 36 25 725 55; baseline 0 -7; x_size 21.5">
  <span class='ocrx_word' title='bbox 36 25 110 45; x_wconf 96'><strong>Records</strong></span>
  <span class='ocrx_word' title='bbox 120 25 150 45; x_wconf 81'>&lt;30</span>
  <span class='ocrx_word' title='bbox 160 25 170 45'>d<em>ay</em>s</span>
  <span class='ocrx_word' title='bbox 180 25 190 45; x_wconf 95'> </span></span></p>
 <span class='ocr_line' title="bbox 36 80 725 100">A whole<br> line</span>
</div>
<div class='ocr_page' title='bbox 100 50 200 150'><span class='ocr_line' title='bbox 110 60 150 70'><span class='ocrx_word' title='bbox 110 60 150 70; x_wconf 99.6'>السجلات</span></span></div>
<div class='ocr_page' title='bbox 0 0 10 10'></div></body></html>"""
KEEP = "Records are kept for 30 days."


def answer(*words: str, sure: int = 96) -> str:
    said = "".join(f"<span class='ocrx_word' title='bbox {20 + 60 * n} 20 {70 + 60 * n} 40; x_wconf {sure}'>{w}</span> " for n, w in enumerate(words))
    return f"<div class='ocr_page' title='bbox 0 0 800 600'><span class='ocr_line' title='bbox 20 20 700 40'>{said}</span></div>"


class HocrTests(unittest.TestCase):
    def test_words_with_their_places(self):
        first, second, third = read_sheets(HOCR.encode())
        self.assertEqual(first, Sheet(900, 600, (Word("Records", (36, 25, 110, 45), 32.9, 96, bold=True, foot=48.0, line=1), Word("<30", (120, 25, 150, 45), 32.9, 81, foot=48.0, line=1), Word("days", (160, 25, 170, 45), 32.9, 0, foot=48.0, line=1),
                                                Word("A whole line", (36, 80, 725, 100), 20.0, 0)), ((10, 290, 800, 292),), photos=((10, 300, 200, 400),)))
        self.assertEqual((second.width, second.height, second.words), (100, 100, (Word("السجلات", (10, 10, 50, 20), 10.0, 99, line=3),)))
        self.assertEqual(third.words, ())

    def test_an_answer_that_is_no_hocr(self):
        page = "<div class='ocr_page' title='bbox 0 0 9 9'>"
        for text, said in (("", "holds no page"), ("{}", "holds no page"), ("<p>Text</p>", "holds no page"), ("\xff", "no UTF-8"), (page, "ends in the middle"), (page + page, "stands in another page"), ("<div class='ocr_page'></div>", "page has no box"),
                           (f"{page}<span class='ocrx_word'>a</span></div>", "word has no box"), (f"{page}<span class='ocrx_word' title='bbox 5 5 1 1'>a</span></div>", "word has no box"), ("<span class='ocrx_word' title='bbox 0 0 1 1'>a</span>", "outside of any page"),
                           ("<b>" * 300, "nested too deeply")):
            with self.subTest(text[:60]), self.assertRaisesRegex(Malformed, said):
                read_sheets(text.encode("latin-1"))

    def test_a_file_that_somebody_made(self):
        found = read_hocr(HOCR.encode())
        self.assertEqual((found.reader, found.unit, found.pages, found.pictures, found.left_out["page without any recognized text"]), ("hocr", "page", 3, 0, 1))
        at = found.text.index("السجلات")
        area = found.area(at, at + 7)
        self.assertEqual((area.page, area.pointer, area.confidence), (2, "box 10 10 50 20", 99))


LOW = re.compile("[gjpqy,]")
HIGH = re.compile("[A-Zbdfhklt0-9]")


def line(text: str, left: int, base: int, em: int, *, sure: int = 96, told: int | None = None, rise: float = 0.0) -> str:
    """A line as a program tells it: the boxes of its words end where their letters end, and the size is only an estimate. A word with `^` is raised."""
    found, x, boxes = [], left, []
    for word in text.split():
        wide, at = round(0.46 * em * len(word.lstrip("^"))), base + rise * (x - left)
        above, below = (0.75, -0.33) if word[0] == "^" else (0.7 if HIGH.search(word) else 0.48, 0.22 if LOW.search(word) else 0)
        word = word.lstrip("^")
        box = x, round(at - above * em), x + wide, round(at + below * em)
        boxes.append(box)
        found.append(f"<span class='ocrx_word' title='bbox {' '.join(map(str, box))}; x_wconf {sure}'>{word}</span>")
        x += wide + round(0.22 * em)
    return named(found, boxes, base - max(b[3] for b in boxes), told or em, rise)


def named(words: list[str], boxes: list[tuple[int, int, int, int]], stands: int, size: int, rise: float = 0.0) -> str:
    around = min(b[0] for b in boxes), min(b[1] for b in boxes), max(b[2] for b in boxes), max(b[3] for b in boxes)
    return f"<span class='ocr_line' title='bbox {' '.join(map(str, around))}; baseline {rise} {stands}; x_size {size}'>{' '.join(words)}</span>"


def arabic(size: int, stands: int, *words: tuple[str, int, int, int, int, int]) -> str:
    """Words with boxes and how sure the program was, from the right to the left."""
    return named([f"<span class='ocrx_word' title='bbox {a} {b} {c} {d}; x_wconf {sure}'>{w}</span>" for w, a, b, c, d, sure in words], [w[1:5] for w in words], stands, size)


def ruled(*boxes: tuple[int, int, int, int], kind: str = "separator") -> str:
    return "".join(f"<div class='ocr_{kind}' title='bbox {' '.join(map(str, box))}'></div>" for box in boxes)


def paper(*parts: str) -> str:
    return f"<div class='ocr_page' title='bbox 0 0 2480 3508'>{''.join(parts)}</div>"


class MeasuredTests(unittest.TestCase):
    """Shapes of pages as they came from a real program."""

    def read(self, *parts: str) -> list[tuple[str, str]]:
        self.found = read_hocr(paper(*parts).encode())
        return [(p.form, self.found.text[p.start:p.end]) for p in self.found.parts]

    def problems(self) -> list[tuple[str, tuple[int, ...] | None]]:
        return [(p.detail, p.place.box) for p in self.found.problems]

    def test_numbers_between_arabic_letters_are_not_raised(self):
        said = self.read(arabic(37, -8, ("لمدة", 1354, 417, 1393, 462, 93), ("30", 1322, 432, 1342, 452, 93), ("يومًا", 1267, 417, 1313, 462, 91), ("ثم", 1195, 417, 1252, 462, 92), ("90", 1160, 432, 1181, 452, 93), ("يومًا.", 1100, 417, 1150, 462, 92)))
        self.assertEqual(said, [("paragraph", "لمدة 30 يومًا ثم 90 يومًا.")])

    def test_only_a_raised_number_is_raised_and_not_the_first_of_a_rising_line(self):
        words = "30 copies are kept for each file and for each team until the end of the next month which begins on the first day after 30 days"
        self.assertEqual(self.read(line(words, 200, 500, 46, rise=0.015)), [("paragraph", words)])
        self.assertEqual(self.read(line("Files are kept for 30 days ^1 after the end.", 200, 500, 46)), [("paragraph", "Files are kept for 30 days ¹ after the end.")])

    def test_words_of_one_line_stay_together_whatever_their_boxes_are(self):
        low = ("حجم", 1040, 991, 1090, 1018, 92)
        said = self.read(arabic(38, -8, ("يتجاوز", 1100, 974, 1170, 1004, 92), low, ("الملف", 960, 974, 1030, 990, 92), ("الواحد", 880, 974, 950, 1000, 92)))
        self.assertEqual(said, [("paragraph", "يتجاوز حجم الملف الواحد")])
        parts = arabic(38, -8, ("يتجاوز", 1100, 974, 1170, 1004, 92), ("حجم", 1040, 996, 1090, 1018, 92)), arabic(38, -8, ("الملف", 960, 974, 1030, 990, 92), ("مدة", 880, 984, 950, 1012, 92))
        self.assertEqual([[w.text for w in row] for row in rows(read_sheets(paper(*parts).encode())[0].words)], [["مدة", "الملف", "حجم", "يتجاوز"]])

    def test_the_size_of_arabic_letters_is_the_one_that_the_program_tells(self):
        """The height at which they stand is often wrong, so a number between them would look much too large."""
        texts = [("تحتفظ", "الخدمة", "بنسخة"), ("لمدة", "30", "يومًا"), ("من", "كل", "مستند.")]
        said = self.read(*(arabic(43, 12 * (n == 1), *((w, 1354 - 110 * k, 417 + 64 * n, 1454 - 110 * k, 462 + 64 * n, 93) for k, w in enumerate(words))) for n, words in enumerate(texts)))
        self.assertEqual(said, [("paragraph", " ".join(w for words in texts for w in words))])

    def test_columns_whose_lines_stand_at_different_heights(self):
        left = ["An account can have up to 250 members and the", "owner of an account names them on one page or", "imports a list that another system has made.", "Each of them can read all files of the account", "unless a folder is closed for some of them and"]
        right = ["names nobody else as a member of that folder.", "Closing a folder needs two owners who agree on", "it, and the second one has to answer in a week.", "Nobody can close a folder that is shared with", "another account or with a page on the internet"]
        for shift, begin in ((18, 0), (46, 0), (-46, 1)):
            with self.subTest(shift):
                said = self.read(*(line(x, 260, 1121 + 64 * n, 46) for n, x in enumerate(left)), *(line(x, 1500, 1121 + shift + 64 * (n - begin), 46) for n, x in enumerate(right)))
                self.assertEqual(" ".join(text for _, text in said), " ".join(left + right))

    def test_letters_show_their_size_better_than_the_program_does(self):
        for rise in (0, 0.02):
            text = [line(x, 260, 1200 + 64 * n, 46, told=42, rise=rise) for n, x in enumerate(("An account can have up to 250 members and the owner of an", "account names them on one page or imports a list of them."))]
            for said, size, told, form in (("Limits of an account", 58, 46, "heading"), ("Limits of an account", 46, 58, "paragraph"), ("Limits of an account", 55, 46, "heading"), ("An account is closed.", 55, 46, "paragraph")):
                with self.subTest(said, rise=rise, size=size):
                    self.assertEqual([x for x, _ in self.read(line(said, 260, 1080, size, told=told, rise=rise), *text)], [form, "paragraph"])

    def test_a_line_that_is_too_long_does_not_pull_text_into_the_table(self):
        table = [line(x, a, y, 30) for x, a, y in (("Plan", 203, 631), ("Kept", 352, 631), ("Basic", 200, 702), ("30 days", 352, 702))]
        flat, steep = [(140, y, 551, y + 4) for y in (582, 653, 724)], [(x, 584, x + 4, 728) for x in (139, 551)]
        said = self.read(line("Teams can extend this period to 365 days for one folder.", 140, 542, 30), *table, ruled(*flat, *steep, (319, 521, 327, 728)))
        self.assertEqual(said, [("paragraph", "Teams can extend this period to 365 days for one folder."), *(("cell", x) for x in ("Plan", "Kept", "Basic", "30 days"))])
        self.assertEqual(self.problems(), [])

    def test_a_table_can_be_open_at_its_top(self):
        table = [line(x, a, y, 30) for x, a, y in (("Kept", 352, 631), ("Basic", 200, 702), ("30 days", 352, 702))]
        self.assertEqual(self.read(*table, ruled((140, 653, 551, 657), (140, 724, 551, 728), *((x, 584, x + 4, 728) for x in (139, 319, 551)))), [("cell", x) for x in ("", "Kept", "Basic", "30 days")])

    def test_what_was_hardly_recognized_is_named_and_is_no_heading(self):
        text = "Files of the Basic plan are kept for 30 days and then deleted."
        said = self.read(line(text, 260, 480, 46), line("we awa re", 260, 700, 120, sure=29), line(text, 260, 900, 46), ruled((260, 1000, 800, 1500), (900, 1000, 940, 1040), kind="photo"))
        self.assertEqual(said, [("paragraph", text), ("paragraph", "we awa re"), ("paragraph", text)])
        self.assertEqual(self.problems(), [("the words here were hardly recognized, so what they say is not known", (260, 642, 698, 700)), ("the program that recognizes characters took this for a picture, so a text in it is missing", (260, 1000, 800, 1500))])
        self.assertEqual((self.found.problems[0].place.page, self.found.left_out), (1, {"pictures without a description": 2}))

    def test_many_places_are_named_as_one(self):
        self.read(*(line("Files are kept here for 30 days and more.", 260, 200 + 90 * n, 46, sure=96 if n % 2 else 20) for n in range(13)))
        self.assertEqual([box[:2] for _, box in self.problems()], [(260, 168)])

    def test_a_row_whose_name_was_missed(self):
        """An empty cell elsewhere, or in the row that names the columns, says nothing."""
        lines = ruled(*((140, y, 551, y + 4) for y in (582, 653, 724, 795)), *((x, 584, x + 4, 799) for x in (139, 319, 551)))
        for words, missed in ((("Plan", "Kept", "Basic", "30 days", "", "90 days"), 1), (("Plan", "Kept", "", "30 days", "", "90 days"), 2), (("", "Kept", "Basic", "30 days", "Team", "90 days"), 0), (("Plan", "Kept", "Basic", "30 days", "Team", ""), 0)):
            with self.subTest(words):
                self.read(*(line(x, (203, 352)[n % 2], 631 + 71 * (n // 2), 30) for n, x in enumerate(words) if x), lines)
                self.assertEqual(self.problems(), [(f"the first cell of {missed} row{'s' if missed > 1 else ''} of this table is empty, and the program that recognizes characters may have missed its words", (141, 584, 553, 797))] if missed else [])
        cells = [arabic(30, 0, (x, a, 611 + 71 * n, a + 90, 631 + 71 * n, 95)) for n, row in enumerate((("الخطة", "المدة"), ("", "30"), ("الفريق", "60"))) for a, x in zip((360, 160), row) if x]
        self.read(*cells, lines)
        self.assertEqual([p[0][:25] for p in self.problems()], ["the first cell of 1 row o"])

    def test_the_number_of_a_list_whose_dot_was_missed_is_no_footnote(self):
        text = "Files of the Basic plan are kept for 30 days and then deleted."
        said = self.read(*(line(text, 260, 480 + 64 * n, 46) for n in range(6)), line("3 Confirm the change with a second owner.", 260, 2900, 40), line("A deleted file cannot be restored after 14 days.", 260, 3000, 40))
        self.assertNotIn("footnote", [form for form, _ in said])


class Invented:
    """Recognizes a picture as the words that it holds."""

    def __init__(self, name: str = "one", limit: int = 100, broken: bool = False):
        self.name, self.limit, self.broken, self.seen = name, limit, broken, []

    def room(self, pictures: int) -> str:
        return "" if pictures <= self.limit - len(self.seen) else "no room"

    def __call__(self, picture: bytes) -> list[Sheet]:
        self.seen.append(picture)
        if self.broken:
            raise Unrecognized("it is broken")
        return [Sheet(100, 100, tuple(Word(f"{w}-{self.name}", (10 * n, 0, 10 * n + 9, 9), 9.0, 95) for n, w in enumerate(picture.decode().split())))]


class ReuseTests(unittest.TestCase):
    """A picture is recognized once. Its text stays until somebody wants another program to read it."""

    def setUp(self):
        self.blobs: dict[str, bytes] = {}
        self.last: Manifest | None = None

    def put(self, data: bytes) -> str:
        from kazproof.domain.wire import digest_bytes
        self.blobs[digest_bytes(data)] = data
        return digest_bytes(data)

    def capture(self, recognizer=None, scans=("scans/",), **files: str) -> dict[str, str]:
        entries = tuple(content_entry(p, d.encode(), "en", self.put) for p, d in sorted((f"scans/{n}.png", d) for n, d in files.items()))
        self.last = attach(Manifest("s", "files", "1", "r", {}, entries), self.blobs.__getitem__, self.put, self.last, lambda p: p.startswith(scans), recognizer)
        texts = {e.path[6:-4]: documents.Transcript.decode(self.blobs[e.transcript]) for e in self.last.entries if e.transcript}
        self.assertEqual({g.subject[6:-4] for g in self.last.gaps}, {n for n, t in texts.items() if t.pictures})
        return {n: t.text or t.problems[0].detail for n, t in texts.items()}

    def test_only_pictures_that_are_pages(self):
        self.assertEqual(self.capture(Invented(), scans=("other/",), a="A"), {})
        self.assertEqual(self.last.policy, {})

    def test_without_a_program_it_is_a_gap(self):
        self.assertEqual(self.capture(a="A"), {"a": "the text of this picture was not recognized"})
        self.assertEqual([(g.subject, g.reason, g.detail) for g in self.last.gaps], [("scans/a.png", "unrecognized", "1 picture of text in it was not recognized")])

    def test_each_picture_is_read_once(self):
        first, second = Invented(), Invented()
        self.assertEqual(self.capture(first, a="A", b="B"), {"a": "A-one", "b": "B-one"})
        before = self.last
        self.assertEqual(self.capture(second, a="A", b="B", c="C", d="C"), {"a": "A-one", "b": "B-one", "c": "C-one", "d": "C-one"})
        self.assertEqual((first.seen, second.seen), ([b"A", b"B"], [b"C"]))
        self.capture(None, a="A", b="B")
        self.assertEqual(self.last, before)

    def test_text_stays_when_the_permission_ends(self):
        self.capture(Invented(), a="A")
        with patch.object(documents, "SCAN", documents.Transcriber("scan", "2", documents.SCAN.read, True)):
            self.assertEqual(self.capture(a="A", b="B"), {"a": "A-one", "b": "the text of this picture was not recognized"})
            self.assertEqual(self.last.policy["readers"]["former"], {"scans/a.png": "1"})
            again = Invented()
            self.assertEqual(self.capture(again, a="A", b="B"), {"a": "A-one", "b": "B-one"})  # The new version of the reader looks at both.
            self.assertEqual((again.seen, "former" in self.last.policy["readers"]), ([b"A", b"B"], False))

    def test_another_program_reads_again(self):
        self.capture(Invented(), a="A")
        self.assertEqual(self.capture(Invented("two"), a="A"), {"a": "A-two"})

    def test_a_broken_program_takes_nothing_away(self):
        self.capture(Invented(), a="A")
        broken = Invented("two", broken=True)
        self.assertEqual(self.capture(broken, a="A", b="B"), {"a": "A-one", "b": "the text of this picture was not recognized, because it is broken"})
        self.assertEqual(self.capture(Invented("two"), a="A", b="B"), {"a": "A-two", "b": "B-two"})

    def test_the_limit_of_a_run(self):
        self.assertEqual(self.capture(Invented(limit=1), a="A", b="B"), {"a": "A-one", "b": "the text of this picture was not recognized"})
        self.assertEqual(self.capture(Invented(limit=1), a="A", b="B"), {"a": "A-one", "b": "B-one"})


PROGRAM = '''import sys
picture = sys.stdin.buffer.read()
with open(sys.argv[1], "a", encoding="utf-8") as log:
    log.write("called\\n")
if picture == b"crash":
    print("secret place", file=sys.stderr)
    sys.exit(3)
if picture == b"other":
    print("no answer")
    sys.exit(0)
if picture == b"slow":
    import time
    time.sleep(60)
sys.stdout.buffer.write(picture)
'''


class ProgramCase(ProjectCase):
    """A project whose pictures an invented program may read. It answers with what is in the picture."""

    def setUp(self):
        super().setUp()
        folder = tempfile.TemporaryDirectory(prefix="kazproof-tests-", ignore_cleanup_errors=True)
        self.addCleanup(folder.cleanup)
        self.elsewhere = Path(folder.name).resolve()
        (self.elsewhere / "read.py").write_text(PROGRAM, encoding="utf-8")
        self.configure(source_toml("help", extra='scans = ["scans/**"]'))
        self.write("help/scans/a.png", answer(*KEEP.split()).encode())
        self.write("help/logo.png", b"picture")
        self.cli("init", self.config)

    def permit(self, until: str = "2099-12-31", **more) -> Path:
        path, project = self.elsewhere / "allowed.toml", load_project(self.config).project
        command = [sys.executable, "-I", str(self.elsewhere / "read.py"), str(self.elsewhere / "calls.txt")]
        rows = {"name": "invented", "command": command, "sources": ["help"], "until": until, **more}
        path.write_text(f'schema = 1\nproject = "{project}"\n[[recognition]]\n' + "".join(f"{k} = {json.dumps(v)}\n" for k, v in rows.items()), encoding="utf-8")
        return path

    def calls(self) -> int:
        path = self.elsewhere / "calls.txt"
        return len(path.read_text(encoding="utf-8").splitlines()) if path.exists() else 0

    def snapshot(self, *more: str | Path) -> dict:
        return self.result("snapshot", self.config, *more, code=None)["sources"][0]

    def transcript(self, path: str):
        with Store.open(load_project(self.config).state, readonly=True) as store:
            return current_view(store, "source:help").transcript(path)


class ProgramTests(ProgramCase):
    def test_from_the_picture_to_the_statement(self):
        found = self.snapshot("--permissions", self.permit())
        self.assertEqual((found["completeness"], found["gaps"], self.calls()), ("complete", [], 1))
        self.cli("extract", self.config)
        self.assertEqual([(x["text"], x["at"]) for x in self.result("statements", self.config)["statements"]], [(KEEP, "page 1 box 20 20 370 40")])
        self.assertIsNone(self.transcript("logo.png"))
        with Store.open(load_project(self.config).state, readonly=True) as store:
            reason = [x.reason for x in store.events() if x.reason.startswith("Captured help")]
        self.assertEqual(reason, [f"Captured help with the permissions {load_project(self.config, permissions=self.permit()).permissions.digest[:16]}"])
        self.assertEqual((self.snapshot()["changed"], self.calls()), (False, 1))  # What was read once stays without a permission.

    def test_without_permission_nothing_starts(self):
        for permission, said in ((None, "needs a permission file"), ({"sources": ["other"]}, "allows no program"), ({"until": "2020-01-01"}, "ended on 2020-01-01")):
            with self.subTest(said):
                found = self.snapshot(*(() if permission is None else ("--permissions", self.permit(**permission))))
                self.assertEqual((found["completeness"], [g["reason"] for g in found["gaps"]]), ("partial", ["unrecognized", "recognition"]))
                self.assertIn(said, found["gaps"][1]["detail"])
        self.assertEqual(self.calls(), 0)

    def test_what_a_program_can_do_wrong(self):
        for picture, said, told in ((b"crash", "ended with code 3", "It said: secret place"), (b"other", "is no hOCR: it holds no page", ""), (b"slow", "no answer within 1 seconds", "")):
            with self.subTest(picture):
                self.write("help/scans/a.png", picture)
                found = self.snapshot("--permissions", self.permit(seconds=1 if picture == b"slow" else 60))
                kept = self.transcript("scans/a.png")
                self.assertIn(said, kept.problems[0].detail)
                self.assertNotIn("secret", kept.encode().decode())
                self.assertIn(told or said, found["gaps"][-1]["detail"])

    def test_a_program_that_does_not_start(self):
        self.write("help/scans/b.png", b"other picture")
        found = self.snapshot("--permissions", self.permit(command=[str(self.elsewhere / "none.exe")]))
        self.assertEqual([g["reason"] for g in found["gaps"]], ["unrecognized", "unrecognized", "recognition"])
        self.assertIn("did not start", found["gaps"][-1]["detail"])

    def test_the_limit_is_told(self):
        self.write("help/scans/b.png", answer("Other").encode())
        path = self.permit(pictures=1)
        self.assertEqual([g["subject"] for g in self.snapshot("--permissions", path)["gaps"]], ["scans/b.png"])
        self.assertIn("The next capture goes on", self.transcript("scans/b.png").problems[1].detail)
        self.assertEqual((self.snapshot("--permissions", path)["gaps"], self.calls()), ([], 2))


def scanned(*pictures: str | bytes, packed: str = "/DCTDecode") -> bytes:
    """A PDF whose first page has a text, and whose other pages hold only a picture. Data of this kind reach the program unchanged."""
    file = pdf.Paper()
    file.page(pdf.line("Backups are written every night.", 20, 150))
    for data in pictures:
        number = file.stream(data.encode() if isinstance(data, str) else data, f"/Type/XObject/Subtype/Image/Width 800/Height 600/BitsPerComponent 8/ColorSpace/DeviceGray/Filter{packed}")
        file.page("q 300 0 0 200 0 0 cm /Im Do Q", resources=f"/XObject<</Im {number} 0 R>>")
    return file.file()


class ScannedPdfTests(ProgramCase):
    """Pages of a PDF that hold only a picture wait for the program like pictures on their own."""

    def setUp(self):
        super().setUp()
        (self.base / "help/scans/a.png").unlink()

    def said(self, path: str = "guide.pdf") -> list[str]:
        return self.transcript(path).text.split("\n")

    def test_from_the_scanned_page_to_the_statement(self):
        self.write("help/guide.pdf", scanned(answer(*KEEP.split()), answer("Second", "page.")))
        found = self.snapshot()
        self.assertEqual((found["completeness"], [(g["subject"], g["reason"], g["detail"]) for g in found["gaps"]][0]), ("partial", ("guide.pdf", "unrecognized", "2 pictures of text in it were not recognized")))
        self.assertEqual(self.said(), ["Backups are written every night."])
        found = self.snapshot("--permissions", self.permit())
        self.assertEqual((found["completeness"], found["gaps"], self.calls()), ("complete", [], 2))
        self.cli("extract", self.config)
        self.assertIn((KEEP, "page 2 box 8 7 139 13"), [(x["text"], x["at"]) for x in self.result("statements", self.config)["statements"]])
        self.assertEqual((self.snapshot("--permissions", self.permit())["changed"], self.snapshot()["changed"], self.calls()), (False, False, 2))

    def test_a_file_with_more_pictures_than_a_run_may_read(self):
        self.write("help/guide.pdf", scanned(answer("One"), answer("Two")))
        found = self.snapshot("--permissions", self.permit(pictures=1))
        self.assertEqual((found["completeness"], [g["reason"] for g in found["gaps"]][:1], self.calls(), self.said()), ("partial", ["unrecognized"], 0, ["Backups are written every night."]))
        self.assertIn("the text of its 2 pictures was not recognized, because invented may read only 1 in one run", self.transcript("guide.pdf").problems[-1].detail)

    def test_files_share_the_pictures_of_a_run(self):
        for name in "abc":
            self.write(f"help/{name}.pdf", scanned(answer("Number", name), answer("Last")))
        path = self.permit(pictures=4)
        self.assertEqual(([g["subject"] for g in self.snapshot("--permissions", path)["gaps"]], self.calls()), (["c.pdf"], 4))
        self.assertEqual((self.snapshot("--permissions", path)["gaps"], self.calls(), self.said("c.pdf")[1:]), ([], 6, ["Number c", "Last"]))

    def test_a_page_that_failed_is_tried_again(self):
        self.write("help/guide.pdf", scanned(answer("One"), b"crash", answer("Three")))
        for calls in (3, 6):  # The program reads all pictures of the file again.
            found = self.snapshot("--permissions", self.permit())
            self.assertEqual((found["gaps"][0]["detail"], self.calls(), self.said()[1:]), ("1 picture of text in it was not recognized", calls, ["One", "Three"]))
        problem, = self.transcript("guide.pdf").problems
        self.assertEqual((problem.place.page, problem.detail), (3, "the text of this picture was not recognized, because the program ended with code 3"))

    def test_what_nobody_can_open_waits_for_nothing(self):
        """It is told in the text, and no capture tries it again."""
        self.write("help/guide.pdf", scanned("invented", packed="/JBIG2Decode"))
        for _ in range(2):
            found = self.snapshot("--permissions", self.permit())
            self.assertEqual((found["gaps"], self.calls()), ([], 0))
        self.assertIn("the text of this picture was not recognized, because", self.cli("read", self.config, "help", "guide.pdf", code=3))
        self.assertEqual(self.run_json("extract", self.config, code=3)["completeness"], "partial")


class PermissionTests(unittest.TestCase):
    def load(self, text: str):
        with tempfile.TemporaryDirectory(prefix="kazproof-tests-") as folder:
            base = Path(folder).resolve()
            (base / "project").mkdir()
            (base / "allowed.toml").write_text(f'schema = 1\nproject = "p"\n{text.replace("BASE", (base / "project").as_posix())}', encoding="utf-8")
            return load_permissions(base / "allowed.toml", "p", base / "project")

    def test_settings(self):
        program = json.dumps(sys.executable)
        row = f'[[recognition]]\nname = "a"\ncommand = [{program}, "x"]\nsources = ["s"]\nuntil = "2099-12-31"\n'
        self.assertEqual((self.load(row).recognition[0].seconds, self.load(row).recognition[0].pictures), (60, 100))
        for text, said in ((row.replace(program, '"tesseract"'), "whole path of a program"), (row + "seconds = 0\n", "seconds expected"), (row + "pictures = 0\n", "pictures expected"), (row + "network = true\n", "unknown key"), (row + row.replace('"s"', '"t"'), "repeats the name"),
                           (row + row.replace('"a"', '"b"'), "one program has to be responsible"), (row.replace('"x"', '"BASE/read.py"'), "a program that recognizes text must lie"), (row.replace('sources = ["s"]', "sources = []"), "nonempty list")):
            with self.subTest(said), self.assertRaisesRegex(InvalidInput, said):
                self.load(text)
        with self.assertRaises(NotPermitted):
            from datetime import datetime, timezone
            self.load(row).to_recognize("t", datetime(2026, 1, 1, tzinfo=timezone.utc))


if __name__ == "__main__":
    unittest.main()
