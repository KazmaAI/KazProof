"""Selectors follow content only when exactly one answer exists."""
from __future__ import annotations

from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests")]

from kazproof.evidence.resolve import resolve, wording
from kazproof.extract.align import align, carry
from kazproof.evidence.view import Row
from kazproof.extract.text import text_digest
from support.views import follow, selector, view

GUIDE = "# Guide\n\n## Limits\n\nKeep **30** days.\n\n## Other\n\nKeep 30 days.\n"
CODE = "import os\n\nDAYS = 14\n\ndef keep(days=DAYS):\n    return days\n"


class PlaceTests(unittest.TestCase):
    """Words that stand twice, with the name of one of the two places."""

    def test_the_named_place_and_no_other(self):
        text = "# A\n\nKeep 30 days.\n\nMore.\n\nKeep 30 days. Keep 30 days.\n"
        now = view({"a.md": text})
        found = lambda at: resolve(selector("quote", quote="Keep 30 days.", at=at), now)  # noqa: E731
        self.assertEqual((found(None).status, found("line 3").status, found("line 3").locator.start_line), ("ambiguous", "resolved", 3))
        self.assertEqual((found("line 7").status, found("line 5").status, found("line 99").status), ("ambiguous", "missing", "missing"))

    def test_the_same_words_elsewhere_do_not_take_its_place(self):
        before = "# A\n\nKeep 30 days.\n\nMore words here.\n\nKeep 30 days.\n"
        named = selector("quote", quote="Keep 30 days.", at="line 3")
        for after, line in (("# A\n\nNew.\n\nKeep 30 days.\n\nMore words here.\n\nKeep 30 days.\n", 5), ("# A\n\nMore words here.\n\nKeep 30 days.\n", None), ("# A\n\nKeep 14 days.\n\nMore words here.\n\nKeep 30 days.\n", None)):
            found = follow(named, view({"a.md": before}), view({"a.md": after}))[1]
            self.assertEqual((found.found, found.locator.start_line if found.locator else None), (line is not None, line), after)

    def test_the_other_place_does_not_get_its_name(self):
        """The named words are gone, and the same words from further down now stand in the third line."""
        before = "# A\n\nKeep 30 days.\n\nMore words here.\n\nKeep 30 days.\n\nThe end is long.\n"
        for after in ("More words here.\n\nKeep 30 days.\n\nThe end is long.\n", "New one.\n\nKeep 14 days.\n\nMore words here.\n\nKeep 30 days.\n\nThe end is long.\n"):
            found = follow(selector("quote", quote="Keep 30 days.", at="line 3"), view({"a.md": before}), view({"a.md": after}))[1]
            self.assertEqual((found.status, found.detail), ("missing", "the words do not stand at line 3 in a.md any more"))
        self.assertEqual(resolve(selector("quote", quote="Keep 30 days.", at="line 5"), view({"a.md": before})).detail, "the words do not stand at line 5 in a.md")

    def test_equal_words_of_two_parts_that_changed_places(self):
        """The lines alone fit, and only what stands beside them tells that these are the words of the other part."""
        said, text = "Keep 30 days.", lambda parts: "\n\n".join(parts) + "\n"
        cases = (  # what stood there, which one was named, what stands there now, and where it is
            (["News", "Summer", said, "Desk", "Winter", said], 5, ["Winter", "Keep 14 days.", "Summer", said], None),
            (["Single", said, "Double", said, "Suite"], 3, ["Double", said, "Single", said, "Suite"], 1),
            ([said, "Desk", "Summer", said, said], 3, ["Summer", said, "Desk", said, said], 1),
            (["Room", said, "Room", "Room", said], 1, ["Room", "Room", "Room", said], None),
            (["Summer", said, "Desk", "Winter", said], 4, ["Summer", said, "Desk", "Winter", "More.", said, "End."], None),
            (["Summer", said, "Desk", "Winter", said, "End."], 4, ["Summer", said, "Desk", "Winter", "More.", said, "End."], 5),
            (["Summer", said, "Desk", "Winter", said, "End."], 4, ["News", "Winter", said, "Other.", "Summer", said], 2),
        )
        for before, named, after, now in cases:
            found = follow(selector("quote", quote=said, at=f"line {2 * named + 1}"), view({"a.md": text(before)}), view({"a.md": text(after)}))[1]
            self.assertEqual((found.status, found.locator and found.locator.start_line), ("missing", None) if now is None else ("resolved", 2 * now + 1), after)

    def test_words_that_became_a_part_of_others(self):
        """The same answer as for an old sentence: the 4 in 40 is another number, also where somebody named the place."""
        for quote, before, after in (("A return costs 4", "A return costs 4 EUR.", "A return costs 40 EUR."), ("costs 4", "It costs 4.", "It costs 4.5 EUR."), ("تكلفة الإرجاع 4", "تكلفة الإرجاع 4 يورو.", "تكلفة الإرجاع 40 يورو.")):
            for at in (None, "line 3"):
                with self.subTest(after=after, at=at):
                    first, found = follow(selector("quote", quote=quote, at=at), view({"a.md": f"# A\n\n{before}\n"}), view({"a.md": f"# A\n\n{after}\n"}))
                    self.assertEqual((first.status, found.status), ("resolved", "missing"))
                    self.assertEqual(follow(selector("quote", quote=quote, at=at), view({"a.md": f"# A\n\n{before}\n"}), view({"a.md": f"# A\n\n{before} More.\n"}))[1].locator.start_line, 3)
        long = "The whole return costs 4"  # Long enough to be looked for in another file.
        self.assertFalse(follow(selector("quote", quote=long), view({"a.md": f"{long} EUR.\n", "b.md": "B.\n"}), view({"a.md": "Gone.\n", "b.md": f"{long}0 EUR.\n"}))[1].found)
        self.assertEqual(follow(selector("quote", quote="retent"), view({"a.md": "Set retention.\n"}), view({"a.md": "# A\n\nSet retention.\n"}))[1].status, "resolved")  # Somebody named a part of a word.


class AnchorTests(unittest.TestCase):
    def test_each_form_finds_its_place(self):
        files = view({"a.md": GUIDE, "a.py": CODE, "a.json": '{"r": {"days": 14}}', "a.html": '<main><p id="x">Keep <b>30</b> days</p></main>',
                      "a.csv": "plan,price\nbasic,5\n", "r.xml": '<testsuite timestamp="2027-07-01T00:00:00"><testcase classname="t" name="keep"/></testsuite>',
                      "t.md": "| Plan | Price |\n|---|---|\n| Basic | $5 |\n"})
        for sel, line, observed in [
                (selector("quote", quote="Keep 30 days.", context=("Limits",)), 5, "Keep 30 days."),
                (selector("lines", lines=(5, 5)), 5, "Keep **30** days."),
                (selector("bytes", lines=(1, 7)), 1, "# Guide"),
                (selector("heading", key="Guide > Other"), 7, "Other\nKeep 30 days."),
                (selector("key", "a.json", "r.days"), 1, 14), (selector("symbol", "a.py", "DAYS"), 3, 14),
                (selector("symbol", "a.py", "keep"), 5, {"signature": "keep(days=DAYS)"}),
                (selector("element", "a.html", "#x"), 1, "Keep 30 days"), (selector("element", "a.html", "main p[id=x]"), 1, "Keep 30 days"),
                (selector("cell", "a.csv", "basic | price"), 2, "5"), (selector("cell", "t.md", "Basic | Price"), 3, "$5"),
                (selector("receipt", "r.xml", "t.keep"), 1, None)]:
            with self.subTest(form=sel.form, key=sel.key):
                found = resolve(sel, files)
                self.assertEqual((found.status, found.locator.start_line), ("resolved", line), found)
                if observed is not None:
                    self.assertEqual(found.observed, observed)
        self.assertEqual(resolve(selector("receipt", "r.xml", "t.keep"), files).observed["outcome"], "passed")

    def test_a_whole_row_of_a_table(self):
        """A reader copies a row as one line. Its words are found as such, and its place has all of its cells."""
        page = "<table><tr><th>Plan</th><th>Price</th></tr><tr><td>Team</td><td><b>24</b> EUR</td></tr><tr><td>Office</td><td>59 EUR</td></tr></table>"
        for quote, status in (("Team 24 EUR", "resolved"), ("Team | 24 EUR", "resolved"), ("Team: 24 EUR", "resolved"), ("Team 24", "missing"), ("24 EUR Team", "missing"), ("Team 59 EUR", "missing"), ("Team | 24 | EUR", "missing"), ("Team, EUR", "missing"), ("24 EUR", "resolved")):
            with self.subTest(quote):
                self.assertEqual(resolve(selector("quote", "a.html", quote=quote), view({"a.html": page})).status, status)
        signs = Row(0, 1, ("Team", "\u2013", "\u2013", "24"), (0, 1, 2, 3))
        self.assertEqual([signs.is_said(x) for x in ("Team \u2013 \u2013 24", "Team | \u2013 | \u2013 | 24", "Team \u2013 24")], [True, True, False])
        self.assertFalse(Row(0, 1, ("Team", "100"), (0, 1)).is_said("Team" + " |" * 400 + " x 100"))  # A wide row with many empty cells takes no time.
        before, after = view({"a.html": page}), view({"a.html": f"<p>New.</p>\n{page}"})
        self.assertEqual([(x.status, x.locator.start_line) for x in follow(selector("quote", "a.html", quote="Team 24 EUR"), before, after)], [("resolved", 1), ("resolved", 2)])
        self.assertEqual(follow(selector("quote", "a.html", quote="Team 24 EUR"), before, view({"a.html": page.replace("24", "26")}))[1].status, "missing")
        found = resolve(selector("quote", "a.html", quote="Team | 24 EUR"), before)
        self.assertEqual([wording(before, found.locator, x) for x in (found.content, text_digest("Team 24 EUR"))], ["Team | 24 EUR", "Team 24 EUR"])

    def test_absent_and_repeated_targets(self):
        files = view({"a.md": GUIDE, "a.py": CODE, "a.json": "{", "b.bin": b"\0\1"}, gaps=(("private/", "denied"),))
        self.assertEqual(resolve(selector("quote", quote="Keep 30 days."), files).status, "ambiguous")
        self.assertEqual(resolve(selector("quote", quote="Keep 31 days."), files).status, "missing")
        self.assertEqual(resolve(selector("lines", lines=(90, 91)), files).status, "missing")
        self.assertEqual(resolve(selector("symbol", "a.py", "gone"), files).status, "missing")
        self.assertEqual(resolve(selector("file", "none.md"), files).status, "missing")
        for sel in (selector("key", "a.json", "a"), selector("quote", "b.bin", quote="x"), selector("file", "private/a.md"), selector("symbol", "a.md", "x")):
            self.assertEqual(resolve(sel, files).status, "inaccessible", sel)

    def test_unrelated_lines_keep_identity(self):
        before = view({"a.md": GUIDE, "a.py": CODE})
        after = view({"a.md": "Intro\n\n" + GUIDE, "a.py": "# note\n\n" + CODE.replace("return days", "return days  # ok")})
        for sel in (selector("lines", lines=(9, 9)), selector("quote", quote="Keep 30 days.", context=("Other",)),
                    selector("symbol", "a.py", "keep"), selector("heading", key="Limits")):
            first, second = follow(sel, before, after)
            self.assertTrue(second.found, second)
            self.assertEqual(first.content, second.content)
            self.assertEqual(second.locator.start_line, first.locator.start_line + 2)

    def test_changed_lines_keep_their_place_but_not_their_digest(self):
        first, second = follow(selector("lines", lines=(5, 5)), view({"a.md": GUIDE}), view({"a.md": "x\n" + GUIDE.replace("**30**", "14")}))
        self.assertEqual((second.status, second.locator.start_line, second.observed), ("moved", 6, "Keep 14 days."))
        self.assertNotEqual(first.content, second.content)

    def test_earlier_position_settles_a_later_duplicate(self):
        base = "# A\n\nKeep 30 days.\n\nEnd\n"
        sel = selector("quote", quote="Keep 30 days.")
        _, second = follow(sel, view({"a.md": base}), view({"a.md": base + "\nKeep 30 days.\n"}))
        self.assertEqual((second.status, second.locator.start_line), ("resolved", 3))
        self.assertEqual(resolve(sel, view({"a.md": base + "\nKeep 30 days.\n"})).status, "ambiguous")

    def test_deleted_blocks_and_moves(self):
        before = view({"a.md": GUIDE, "a.py": CODE, "b.py": "X = 1\n"})
        key = selector("symbol", "a.py", "keep")
        body = "\ndef keep(days=DAYS):\n    return days\n"
        gone = CODE.replace(body, "")
        self.assertEqual(follow(key, before, view({"a.md": GUIDE, "a.py": gone, "b.py": "X = 1\n"}))[1].status, "missing")
        _, moved = follow(key, before, view({"a.md": GUIDE, "a.py": gone, "b.py": "X = 1\n" + body}))
        self.assertEqual((moved.status, moved.locator.path), ("moved", "b.py"))
        both = view({"a.md": GUIDE, "a.py": gone, "b.py": body, "c.py": body})
        self.assertEqual(follow(key, before, both)[1].status, "ambiguous")
        changed = view({"a.md": GUIDE, "a.py": gone, "b.py": body.replace("return days", "return 1")})
        self.assertEqual(follow(key, before, changed)[1].status, "missing")
        self.assertEqual(follow(selector("lines", lines=(7, 9)), before, view({"a.md": "# Guide\n"}))[1].status, "missing")

    def test_renamed_files(self):
        before, sel = view({"a.md": GUIDE}), selector("heading", key="Limits")
        _, moved = follow(sel, before, view({"docs/a.md": GUIDE}))
        self.assertEqual((moved.status, moved.locator.path), ("moved", "docs/a.md"))
        _, unsure = follow(sel, before, view({"x/a.md": GUIDE, "y/a.md": GUIDE}))
        self.assertEqual((unsure.status, unsure.candidates), ("ambiguous", ("x/a.md", "y/a.md")))
        _, hidden = follow(sel, before, view({"b.md": "x"}, gaps=(("*", "unavailable"),)))
        self.assertEqual(hidden.status, "inaccessible")

    def test_values_ignore_layout_and_follow_meaning(self):
        sel = selector("key", "a.toml", "r.days")
        before = view({"a.toml": "[r]\ndays = 14\n"})
        first, same = follow(sel, before, view({"a.toml": "# note\n[r]\nother = 1\ndays   =   14 # x\n"}))
        self.assertEqual(first.content, same.content)
        first, changed = follow(sel, before, view({"a.toml": "[r]\ndays = 30\n"}))
        self.assertNotEqual(first.content, changed.content)
        self.assertEqual(follow(sel, before, view({"a.toml": "[r]\n"}))[1].status, "missing")

    def test_comments_and_hidden_text_do_not_count(self):
        page = view({"a.html": "<p hidden>Keep 30 days.</p><!-- Keep 30 days. --><p>Other</p>", "a.md": "<!-- Keep 30 days. -->\n"})
        self.assertEqual(resolve(selector("quote", "a.html", quote="Keep 30 days."), page).status, "missing")
        self.assertEqual(resolve(selector("quote", quote="Keep 30 days."), page).status, "missing")

    def test_context_is_reported_apart_from_content(self):
        sel = selector("quote", quote="Keep 30 days")
        before = view({"a.md": "# Basic\n\nKeep 30 days.\n"})
        _, qualified = follow(sel, before, view({"a.md": "# Basic\n\nKeep 30 days only when online.\n"}))
        _, renamed = follow(sel, before, view({"a.md": "# Pro\n\nKeep 30 days.\n"}))
        first = resolve(sel, before)
        self.assertTrue(first.content == qualified.content == renamed.content)
        self.assertNotEqual(first.dependencies["block"], qualified.dependencies["block"])
        self.assertNotEqual(first.dependencies["heading"], renamed.dependencies["heading"])


class TreeTests(unittest.TestCase):
    def test_inventory_and_absence(self):
        files = {"a.py": "A = 1\n_B = 2\n", "b/c.py": "def d(): pass\n"}
        found = resolve(selector("inventory", "**/*.py", "symbols"), view(files))
        self.assertEqual(found.observed, ["A", "d"])
        for key, absent in (("symbol:Z", True), ("symbol:A", False), ("quote:_B", False), ("file:**/*.md", True)):
            self.assertIs(resolve(selector("absence", "**/*.py", key), view(files)).observed, absent, key)

    def test_absence_needs_a_complete_listing(self):
        files = {"a.py": "A = 1\n"}
        self.assertEqual(resolve(selector("absence", "**/*.py", "symbol:Z"), view(files, gaps=(("*", "denied"),))).status, "inaccessible")
        self.assertEqual(resolve(selector("absence", "**/*.py", "symbol:Z"), view({**files, "b.py": "def ("})).status, "inaccessible")
        self.assertEqual(resolve(selector("inventory", "**/*.py", "secrets"), view(files)).status, "inaccessible")


class AlignmentTests(unittest.TestCase):
    def test_ranges_are_carried_through_edits(self):
        old = list("abcdef")
        for new, start, end, wanted in [("xabcdef", 1, 3, (2, 4, True)), ("abXdef", 2, 3, (2, 3, False)), ("abef", 2, 4, None),
                                        ("abcXdef", 2, 4, (2, 5, False)), ("abcXdef", 3, 4, (4, 5, True)), ("abcdef", 0, 6, (0, 6, True))]:
            self.assertEqual(carry(align(old, list(new)), start, end), wanted, new)

    def test_long_files_use_unique_lines(self):
        old = [f"line {i}" if i % 3 else "}" for i in range(6000)]
        new = ["top", *old[:2500], "inserted", *old[2500:4000], *old[4100:], "end"]
        ops = align(old, new)
        self.assertEqual(carry(ops, 3001, 3003), (3003, 3005, True))
        self.assertIsNone(carry(ops, 4020, 4030))
        self.assertEqual(ops[0][:2], ("insert", 0))


if __name__ == "__main__":
    unittest.main()
