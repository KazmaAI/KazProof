"""What counts as a change: values, text, moves, comments, listings and unreadable files."""
from __future__ import annotations

from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests")]

from kazproof.observe.changes import compare_views
from support.views import view


class ChangeTests(unittest.TestCase):
    def changes(self, before: dict, after: dict, **extra) -> list[tuple]:
        self.found = compare_views(view(before), view(after, **extra), "source:sample")
        return [(c.kind, c.entity, c.path, c.name, c.before, c.after) for c in self.found.changes]

    def test_values_and_comments_of_data(self):
        old = "# default\n[retention]\ndays = 30\nplan = 'basic'\n"
        self.assertEqual(self.changes({"a.toml": old}, {"a.toml": old.replace("30", "14")}),
                         [("modified", "key", "a.toml", "retention.days", "30", "14")])
        self.assertEqual(self.changes({"a.toml": old}, {"a.toml": "[retention]\nplan = 'basic'\ndays = 30  # new\n"})[0][:2], ("layout", "file"))
        self.assertFalse(self.found.changes[0].effect)
        self.assertEqual({c[:2] + c[3:4] for c in self.changes({"a.toml": old}, {"a.toml": old.replace("plan", "tier")})},
                         {("removed", "key", "retention.plan"), ("added", "key", "retention.tier")})

    def test_rows_with_equal_names_are_not_lost(self):
        self.assertEqual(len(self.changes({"a.csv": "id,v\nx,1\nx,2\n"}, {"a.csv": "id,v\nx,1\nx,3\n"})), 1)

    def test_code(self):
        old = "LIMIT = 30\n\ndef clean(days):\n    return days > LIMIT\n"
        self.assertEqual(self.changes({"a.py": old}, {"a.py": old.replace("30", "14")}), [("modified", "symbol", "a.py", "LIMIT", "30", "14")])
        self.assertEqual([c[0] for c in self.changes({"a.py": old}, {"a.py": '"""Text."""\n# note\n' + old})], ["layout"])
        # Callers of the old name break, so a new name is a removal and an addition.
        self.assertEqual([c[0] + c[3] for c in self.changes({"a.py": old}, {"a.py": old.replace("def clean", "def purge")})], ["removedclean", "addedpurge"])

    def test_moved_and_copied_definitions(self):
        clean = "def clean(days):\n    return days > 3\n"
        self.assertEqual(self.changes({"a.py": "A = 1\n" + clean, "b.py": "B = 1\n"}, {"a.py": "A = 1\n", "b.py": "B = 1\n" + clean}),
                         [("moved", "symbol", "b.py", "clean", "a.py", "b.py")])
        found = self.changes({"a.py": "A = 1\n" + clean, "b.py": "B = 1\n"}, {"a.py": "A = 1\n", "b.py": "B = 1\n" + clean, "c.py": clean})
        self.assertNotIn("moved", {c[0] for c in found})

    def test_visible_text(self):
        old = "# Guide\n\nKeep *records* for 30 days.\n\nOnly when online.\n"
        self.assertEqual(self.changes({"g.md": old}, {"g.md": old.replace("30", "14")}),
                         [("modified", "text", "g.md", "Guide", "Keep records for 30 days.", "Keep records for 14 days.")])
        self.assertEqual(self.changes({"g.md": old}, {"g.md": old.replace("\nOnly when online.\n", "")}),
                         [("removed", "text", "g.md", "Guide", "Only when online.", None)])
        self.assertEqual([c[0] for c in self.changes({"g.md": old}, {"g.md": old.replace("*records*", "**records**").replace("\n\n", "\n\n\n")})], ["layout"])

    def test_changed_parent_heading(self):
        old = "# Basic plan\n\nKeep records for 30 days.\n"
        found = self.changes({"g.md": old}, {"g.md": old.replace("Basic", "Pro")})
        self.assertIn(("modified", "heading", "g.md", "Pro plan", "Basic plan", "Pro plan"), found)

    def test_hidden_and_visible_html(self):
        old = "<p>Kept 30 days.</p><div hidden>Draft</div><img alt='Old chart' src='a.png'>"
        self.assertEqual(self.changes({"p.html": old}, {"p.html": old.replace("Old chart", "New chart")})[0][4:], ("Old chart", "New chart"))
        self.assertEqual([c[0] for c in self.changes({"p.html": old}, {"p.html": old.replace("<p>", "<p class='x'>")})], ["layout"])

    def test_files(self):
        base = {"a.txt": "one\n", "b.txt": "two\n"}
        self.assertEqual(self.changes(base, {"c.txt": "one\n", "b.txt": "two\n"}), [("renamed", "file", "c.txt", "c.txt", "a.txt", "c.txt")])
        self.assertEqual(self.found.paths, {"a.txt", "c.txt"})
        self.assertEqual([c[:3] for c in self.changes(base, {"b.txt": "two\n", "d.txt": "new\n"})], [("added", "file", "d.txt"), ("removed", "file", "a.txt")])
        self.assertTrue(self.found.trees)
        self.assertEqual(self.changes(base, base), [])
        self.assertFalse(self.found.changed)

    def test_moved_and_edited_files(self):
        page = "# Guide\n\nFirst sentence.\n\nSecond sentence.\n\nThird sentence.\n"
        found = self.changes({"a.md": page}, {"b/a.md": page.replace("Third", "Last")})
        self.assertEqual(found, [("renamed", "file", "b/a.md", "b/a.md", "a.md", "b/a.md"),
                                 ("modified", "text", "b/a.md", "Guide", "Third sentence.", "Last sentence.")])
        # Two equally similar files, or hardly any shared lines, are no move.
        both = self.changes({"a.md": page}, {"b.md": page.replace("Third", "Last"), "c.md": page.replace("Third", "Next")})
        self.assertEqual({(c[0], c[2]) for c in both}, {("removed", "a.md"), ("added", "b.md"), ("added", "c.md")})
        other = self.changes({"a.md": page}, {"b.md": "# Guide\n\nOne.\n\nTwo.\n\nThree.\n\nFour.\n"})
        self.assertEqual({c[0] for c in other}, {"removed", "added"})

    def test_an_incomplete_listing_is_not_a_deletion(self):
        found = self.changes({"a/x.txt": "one\n", "b.txt": "two\n"}, {"b.txt": "two\n"}, gaps=[("a/", "denied")])
        self.assertEqual([c[:3] for c in found], [("unknown", "file", "a/x.txt")])

    def test_unreadable_content_is_reported(self):
        found = self.changes({"a.json": '{"a": 1}'}, {"a.json": '{"a": '})
        self.assertEqual([c[:3] for c in found], [("modified", "text", "a.json")])
        self.assertEqual([c[0] for c in self.changes({"a.py": "A = 1\n"}, {"a.py": "A = (\n"})], ["modified"])


if __name__ == "__main__":
    unittest.main()
