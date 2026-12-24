"""Pages are read completely: every word has a block, an exclusion or a named problem, at its exact place."""
from __future__ import annotations

from pathlib import Path
import random
import re
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests")]

from kazproof.extract.documents import read
from kazproof.extract.regions import Document
from kazproof.extract.text import blanked, squash

PAGES = ROOT / "tests" / "fixtures" / "pages"
TYPES = {".md": "text/markdown", ".html": "text/html", ".txt": "text/plain"}


def load(name: str) -> Document:
    path = PAGES / name
    return read(path.read_bytes(), TYPES[path.suffix], name)


def parse(text: str, kind: str = ".md") -> Document:
    return read(text.encode("utf-8"), TYPES[kind])


def shown(document: Document, *forms: str) -> list[str]:
    return [squash(b.text) for b in document.blocks if b.form in forms and b.status == "parsed"]


class NameTests(unittest.TestCase):
    def test_a_name_is_blanked_as_a_word(self):
        for text, name, wanted in (("a default is a", "a", "- default is -"), ("two files in file", "file", "two files in -"), ("two files", "file", "two -s"), ("وcsv هنا", "csv", "و- هنا"), ("--days, --days-old", "--days", "-, --old"), ("text", "", "text")):
            with self.subTest(text):
                self.assertEqual(blanked(text, name, "-"), wanted)


class PageTests(unittest.TestCase):
    def test_markdown_page(self):
        page = load("export.md")
        self.assertEqual(shown(page, "paragraph"), [
            "Exports contain at most 5,000 rows — see limits and --limit. A second line of the same paragraph.",
            "Exports of more than 5000 rows are split.", "You need the Owner role.", "Links expire after 24 hours.",
            "No. Deleted records are never part of an export.", "Term with Ctrl+E and text. Next line."])
        notices = [(b.attrs.get("notice"), squash(b.text)) for b in page.blocks if b.attrs.get("notice")]
        self.assertEqual(notices, [("warning", "Large workspaces"), ("warning", "Exports of more than 5000 rows are split."),
                                   ("note", "Before you start"), ("note", "You need the Owner role."), ("note", "Billing contacts cannot export."),
                                   ("important", "Links expire after 24 hours.")])
        cells = {(b.attrs["row_name"], b.attrs["column_name"]): squash(b.text) for b in page.blocks if b.form == "cell" and b.attrs["row"]}
        self.assertEqual((cells["Basic", "Price"], cells["Enterprise", "Rows"], cells["Enterprise", "Price"]), ("$10", "50|000", "a|b"))
        self.assertEqual(shown(page, "alt"), ["Export dialog with two formats", "Chart of rows"])
        self.assertEqual(shown(page, "caption", "footnote"), ["Rows per minute", "The limit is counted per file. It has two lines."])
        self.assertEqual(shown(page, "label"), ["Large workspaces", "Before you start", "Dialog", "Can I export deleted records?", "All limits"])
        self.assertEqual([(b.form, b.detail) for b in page.problems], [("template", "this template instruction was not expanded"),
                                                                     ("component", "this component or script line was not expanded")])
        self.assertEqual({b.detail for b in page.blocks if b.status == "excluded"}, {"comment", "page settings", "hidden from every reader"})
        self.assertEqual(dict(page.data.leaves())["plan"].value, "basic")

    def test_pipes_and_backticks_in_a_row(self):
        """An escaped pipe is a pipe, also inside code. A bare one inside code ends a cell for some tools, so the header decides."""
        for row, wanted in (("| `a|b` | c |", ["a|b", "c"]), ("| `a\\|b` | c |", ["a|b", "c"]), ("| ``a`\\|`` | c \\` |", ["a`|", "c `"]), ("| a \\` | b` |", ["a `", "b`"]), ("| ` | ` |", ["`", "`"]),
                            ("| \\`x | y` |", ["`x", "y`"]), ("| `a` | `b\\|` |", ["a", "b|"]), ("| a\\\\ | b |", ["a\\", "b"])):
            with self.subTest(row):
                page = read(f"| h | i |\n| --- | --- |\n{row}\n".encode(), "text/markdown", "a.md")
                cells = [b for b in page.blocks if b.form == "cell" and b.attrs["row"]]
                self.assertEqual(([b.text.strip() for b in cells], page.problems), (wanted, []))
        page = read("| h |\n| --- |\n| see `a\\|b` now |\n".encode(), "text/markdown", "a.md")
        block = page.blocks[-1]
        at = block.text.index("|")
        self.assertEqual([page.text.text[slice(*block.source(a, b))] for a, b in ((at, at + 1), (at + 1, at + 2))], ["\\|", "b"], "every character is found again in the file")

    def test_emphasis_ends_with_its_link_or_picture(self):
        for text, wanted in {"![a **b](x.png)** d": "** d", "x **y ![a **b](x.png) c** d": "x y c d", "[a **b](x) c** d": "a **b c** d", "[a **b**](x) **c** d": "a b c d"}.items():
            with self.subTest(text=text):
                self.assertEqual(shown(parse(text + "\n"), "paragraph"), [wanted])

    def test_tabs(self):
        page = parse('=== "Linux"\n\n    Run `kit`.\n\n    - fast\n\n===! "On Windows"\n\n    Run `kit.exe`.\n\nAfter that, wait.\n\nTitle\n===\n')
        self.assertEqual([(b.form, squash(b.text), b.attrs.get("tab")) for b in page.blocks],
                         [("label", "Linux", "Linux"), ("paragraph", "Run kit.", "Linux"), ("list_item", "fast", "Linux"), ("label", "On Windows", "On Windows"), ("paragraph", "Run kit.exe.", "On Windows"),
                          ("paragraph", "After that, wait.", None), ("heading", "Title", None)])

    def test_steps_know_their_list(self):
        for page in (load("export.md"), parse("<ol><li>Open.<li>Select.<li>Choose:<ul><li>CSV<li>JSON</ul></ol>", ".html")):
            items = [b for b in page.blocks if b.form == "list_item" and "notice" not in b.attrs]
            self.assertEqual([(b.attrs["ordinal"], b.attrs["depth"]) for b in items], [(1, 1), (2, 1), (3, 1), (None, 2), (None, 2)])
            self.assertEqual(len({b.attrs["list"] for b in items[:3]}), 1)
            self.assertEqual({b.attrs["within"] for b in items[3:]}, {items[2].attrs["item"]})
        numbered = parse("<ol start=4><li>a<li value=9>b<li>c</ol>", ".html")
        self.assertEqual([b.attrs["ordinal"] for b in numbered.blocks], [4, 9, 10])
        two = parse("- a\n- b\n\nText.\n\n- c\n1. d\n")
        self.assertEqual(len({b.attrs["list"] for b in two.blocks if b.form == "list_item"}), 3)

    def test_html_page(self):
        page = load("export.html")
        self.assertIn("Exports contain at most 5,000 rows. Second line.", shown(page, "paragraph"))
        self.assertEqual(shown(page, "label"), ["Main", "Close dialog", "×", "Start export", "File name", "Demo", "Can I export deleted records?"])
        self.assertEqual({(b.attrs["row_name"], b.attrs["column_name"]): b.text for b in page.blocks if b.form == "cell" and b.attrs["row"] and
                          b.attrs["column_name"] == "Rows"}, {("Basic", "Rows"): "5,000", ("Enterprise", "Rows"): "50,000"})
        self.assertEqual([b.attrs.get("summary") for b in page.blocks if b.text == "No."], ["Can I export deleted records?"])
        self.assertEqual({(b.form, b.status) for b in page.blocks if b.status != "parsed"},
                         {("style", "excluded"), ("script", "excluded"), ("paragraph", "excluded"), ("embedded", "unsupported")})

    def test_arabic_and_plain_pages(self):
        page = load("limits.ar.md")
        self.assertIn("يحتوي ملف التصدير على ٥٠٠٠ صف كحد أقصى. لا يمكن لجهات الفوترة التصدير.", shown(page, "paragraph"))
        self.assertEqual([b.attrs["ordinal"] for b in page.blocks if b.form == "list_item"], [1, 2])
        notes = load("notes.txt")
        self.assertEqual([(b.form, b.heading) for b in notes.blocks][2:4], [("heading", ("Release notes",)), ("list_item", ("Release notes", "Fixes"))])

    def test_broken_regions_stay_visible(self):
        page = load("broken.md")
        self.assertEqual([(b.form, b.status, page.text.line_of(b.start)) for b in page.problems],
                         [("front_matter", "malformed", 2), ("cell", "malformed", 8), ("cell", "malformed", 9), ("comment", "malformed", 11)])
        self.assertIn("Text after the comment start.", page.text.text[page.problems[-1].start:page.problems[-1].end])
        self.assertEqual([b.detail for b in parse("<p>a</b><div>b", ".html").problems], ["</b> closes nothing", "<div> is never closed"])


class AccountTests(unittest.TestCase):
    def check(self, document: Document, source: str) -> None:
        self.assertEqual([source[a:b] for a, b in document.unread()], [], source)
        for block in document.blocks:
            if not block.runs:
                continue
            for start in range(len(block.text)):
                a, b = block.source(start, start + 1)
                piece = source[a:b]
                same = piece == block.text[start] or piece.startswith("&") or piece.startswith("\\") or block.text[start].isspace()
                self.assertTrue(same, (block, start, piece))

    def test_every_fixture_page(self):
        for path in sorted(PAGES.iterdir()):
            with self.subTest(path.name):
                self.check(load(path.name), path.read_text(encoding="utf-8"))

    def test_a_skipped_line_is_noticed(self):
        page = load("export.md")
        page.blocks = [b for b in page.blocks if "expire" not in b.text]
        self.assertEqual([page.text.text[a:b] for a, b in page.unread()], ["Links expire after 24 hours"])

    def replay(self, seed: int) -> None:
        """Pieces of notation in any order and nesting. No word may vanish, although much of it is unusual or broken."""
        dice = random.Random(seed)
        words = iter(f"w{n}" for n in range(10_000))
        pieces = ["{0} {1}", "**{0}** *{1}* `{2}`", "# {0}", "## {0} {{#a}}", "- {0}", "  - {0}", "1. {0}\n   {1}", "3) {0}", "> {0}\n> - {1}", "> [!NOTE]\n> {0}",
                  "```sh {0}\n{1}\n```", "~~~\n{0}", "    {0}", "| {0} | {1} |\n| --- | --- |\n| {2} | {3} |", "| {0} | {1} |\n| - | - |\n| {2} |", "::: tip {0}\n{1}\n:::",
                  "!!! note \"{0}\"\n    {1}", "??? tip\n    {0}", "<div>{0}\n<p>{1}</p></div>", "<details>\n<summary>{0}</summary>\n\n{1}\n\n</details>", "<p hidden>{0}</p>",
                  "[{0}](a.md \"{1}\") {2}", "![{0}](a.png)", "[{0}]: a.md \"{1}\"", "[^1]: {0}\n    {1}", "<!-- {0} -->", "<!-- {0}", "{0}\n===", "{0}\n---", "---", "",
                  "a <span hidden>{0}</span> {1}", "{0} \\\n{1}", "&lt;{0}&gt; {1}", "- [x] {0}", "<img alt=\"{0}\" src=a>", "{{{{ {0} }}}}", "\t{0}", "* * *", "<{0}@example.invalid>",
                  "<table><tr><th>{0}<td>{1}</table>", "[{0}][{1}]", "***{0}** {1}*", "`` {0} ` {1} ``", "<script>{0}\n\n{1}</script>", "{0}|{1}\n-|-\n{2}|{3}"]
        lines = [dice.choice(pieces).format(*(next(words) for _ in range(4))) for _ in range(12)]
        source = "".join(line + dice.choice(["\n", "\n\n", "\r\n"]) for line in lines)
        document = read(source.encode(), "text/markdown")
        self.check(document, source)
        kept = " ".join([source[b.start:b.end] for b in (*document.blocks, *document.problems)] + [source[a:b] for a, b in document.markup])
        self.assertEqual(set(re.findall(r"w\d+", source)) - set(re.findall(r"w\d+", kept)), set(), source)
        # Notation holds no words except the language of a fence, the name of a link and an address inside HTML.
        lost = {w for a, b in document.markup for w in re.findall(r"w\d+", source[a:b])} - set(re.findall(r"w\d+", " ".join(b.text for b in document.blocks)))
        names = {w for pair in re.findall(r"(?:```sh |\]\[)(w\d+)|<(w\d+)@", source) for w in pair}
        self.assertLessEqual(lost, names, source)

    def test_random_notation(self):
        for seed in range(400):
            with self.subTest(seed):
                self.replay(seed)


if __name__ == "__main__":
    unittest.main()
