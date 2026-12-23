"""Generated tables: what they show, where they come from, and that nobody's page changes without a person."""
from __future__ import annotations

import json
from pathlib import Path
import random
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests")]

from kazproof.domain.errors import InvalidInput
from kazproof.evidence.reference import Part, Table, table
from kazproof.evidence.view import View
from kazproof.extract.documents import read
from kazproof.project import Internal, Reference
from kazproof.review import generated, patch
from kazproof.review.generated import WORDS, fingerprint, regions, words_for, written
from support.project import ProjectCase, source_toml
from support.site import capture

PROGRAM = '''import argparse, os
parser = argparse.ArgumentParser(prog="records")
inner = parser.add_subparsers(dest="command")
export = inner.add_parser("export", help="Write records to a file.")
export.add_argument("target", help="File to write")
export.add_argument("--days", "-d", type=int, default=30, help="Days | that are kept")
export.add_argument("--plan", choices=["basic", "regulated"], default="basic", help="Plan of the customer")
export.add_argument("--force", action="store_true", help="Overwrite the file")
export.add_argument("--name", required=True)
export.add_argument("--tag", action="append", help="Label")
export.add_argument("--trace", help=argparse.SUPPRESS)
export.add_argument("--probe", help="For the support team")
inner.add_parser("purge", help="Delete old records.")
args = parser.parse_args()
if args.days < 1:
    parser.error("days")
print(args)
'''
SETTINGS = "[retention]\ndays = 30\nstrict = true\n[retention.trial]\ndays = 7.5\n[[plans]]\nid = \"basic\"\nprice = 5\nregions = [\"eu\", \"us\"]\nnote = \"For small teams\"\n[[plans]]\nid = \"regulated\"\nprice = 20\n" \
           "[[plans]]\nid = \"old\"\nprice = 1\nhidden = true\n"
SUPPORT = Internal("support", ("records export --probe",), "Only the support team uses it")


def spec(**fields) -> Reference:
    return Reference(**{**dict(id="t", source="product", command=None, path=None, key=None, show="options", columns=("name", "default", "meaning")), **fields})


def view(files: dict[str, str]) -> View:
    blobs: dict[str, bytes] = {}
    return View("source:product", "snapshot:product", capture("product", files, blobs), blobs.__getitem__)


def markdown(found: Table, *, tag: str = "en", show: str = "options", **options) -> list[str]:
    return written(found, "t", "product/cli.py", show=show, tag=tag, words=words_for(tag, {}), page=False, **options).split("\n")


class SourceTests(unittest.TestCase):
    """What a table says about a program, a settings file and a list."""

    def setUp(self):
        self.view = view({"cli.py": PROGRAM, "settings.toml": SETTINGS})

    def test_options_of_a_command(self):
        found = table(self.view, spec(command="records export", columns=("name", "takes", "default", "allowed", "meaning")), [SUPPORT])
        self.assertEqual(markdown(found)[2:-2], [
            "| Option | Value | Default | Allowed | Meaning |", "| --- | --- | --- | --- | --- |",
            "| `<target>` | text | required | any | File to write |", "| `--days`, `-d` | whole number | `30` | at least `1` | Days \\| that are kept |",
            "| `--plan` | text | `basic` | `basic`, `regulated` | Plan of the customer |", "| `--force` | none | off | none | Overwrite the file |",
            "| `--name` | text | required | any | not described |", "| `--tag` | text, may be repeated | not set | any | Label |"])
        self.assertEqual((found.path, found.paths), ("cli.py", ("cli.py",)))
        self.assertEqual(dict(found.left_out), {"records export --trace": "it is not shown in the help of the program", "records export --probe": "Only the support team uses it"})

    def test_a_default_with_a_condition(self):
        code = PROGRAM.replace('default=30', 'default=None').replace('if args.days < 1', 'if args.days is None:\n    args.days = 60 if args.plan == "regulated" else 30\nif args.days < 1')
        found = table(view({"cli.py": code}), spec(command="records export", columns=("name", "default")), ())
        row = next(x for x in markdown(found) if "--days" in x)
        self.assertRegex(row, r"`60` if `[^`]*--plan[^`]*regulated[^`]*`, `30`")

    def test_commands(self):
        found = table(self.view, spec(command="records", show="commands", columns=("name", "meaning")), ())
        self.assertEqual(markdown(found, show="commands")[2:-2], ["| Command | Meaning |", "| --- | --- |", "| `records export` | Write records to a file. |", "| `records purge` | Delete old records. |"])

    def test_settings_and_rows(self):
        found = table(self.view, spec(path="settings.toml", key="retention", show="values", columns=("name", "value")), ())
        self.assertEqual(markdown(found, show="values")[4:-2], ["| `days` | `30` |", "| `strict` | `true` |", "| `trial.days` | `7.5` |"])
        found = table(self.view, spec(path="settings.toml", key="retention.days", show="values", columns=("name", "value")), ())
        self.assertEqual(markdown(found, show="values")[4:-2], ["| `retention.days` | `30` |"])
        found = table(self.view, spec(path="settings.toml", key="plans", show="rows", columns=("name", "price", "regions", "note")), ())
        self.assertEqual(markdown(found, show="rows")[2:-2], ["| Name | `price` | `regions` | `note` |", "| --- | --- | --- | --- |", "| `basic` | `5` | `eu`, `us` | For small teams |", "| `regulated` | `20` | none | none |"])
        self.assertEqual(found.left_out, [("old", "the registry says hidden = true")])
        found = table(self.view, spec(path="settings.toml", key="plans", show="rows", columns=("name",)), [Internal("later", ("regulated",), "Not sold yet")])
        self.assertEqual((markdown(found, show="rows")[4:-2], found.left_out), (["| `basic` |"], [("regulated", "Not sold yet"), ("old", "the registry says hidden = true")]))

    def test_what_cannot_be_read_gives_no_table(self):
        twice = {"cli.py": PROGRAM, "other.py": PROGRAM}
        long = {"cli.py": PROGRAM.replace("args = parser", "for a in range(400):\n    for b in range(400):\n        for c in range(400):\n            pass\nargs = parser")}
        open_ = {"cli.py": PROGRAM.replace('export.add_argument("target"', 'export.add_argument(os.environ["OPTION"])\nexport.add_argument("target"')}
        unsure = {"cli.py": PROGRAM.replace("default=30", "default=load()").replace("import argparse, os", "import argparse, os\nfrom elsewhere import load")}
        for files, wanted, why in (
                (twice, spec(command="records export"), "several files define"), (None, spec(command="records import"), "no command records import"),
                (unsure, spec(command="records export"), "--days: its default is"), (long, spec(command="records", show="commands", columns=("name",)), "not read to its end"),
                (open_, spec(command="records export"), "an option that is only known when it runs"), (None, spec(path="none.toml", show="values"), "there is no none.toml"),
                (None, spec(path="settings.toml", key="limits", show="values"), "has no limits"), (None, spec(path="settings.toml", key="plans", show="rows", columns=("name", "cost")), "no row has cost"),
                ({"a.json": '[{"a": 1}]'}, spec(path="a.json", show="rows", columns=("name", "a")), "a row without name, id or key"),
                ({"a.json": json.dumps({"rows": [{"id": f"n{n}", "a": 1} for n in range(2001)]})}, spec(path="a.json", key="rows", show="rows", columns=("name",)), "more than 2000 rows"),
                ({"a.json": '{"rows": [{"id": "x", "a": {"b": 1}}]}'}, spec(path="a.json", key="rows", show="rows", columns=("name", "a")), "a of x is not a single value"),
                ({"a.json": '{"rows": []}'}, spec(path="a.json", key="rows", show="rows", columns=("name",)), "nothing is left")):
            with self.subTest(why), self.assertRaisesRegex(InvalidInput, why):
                table(view(files) if files else self.view, wanted, ())


class NotationTests(unittest.TestCase):
    NASTY = ("|", "`", "``", "\\", "*", "_", "<b>", "-->", "<!--", "&amp;", "[x](y)", "{{ x }}", "~~", "#", "نص", " ", "a", "30", "--days", "<script>", "'", '"', "$", "max_rows", "!", "kazproof:end t")

    def test_the_reader_sees_exactly_what_the_source_says(self):
        """Our own reader reads the table back. Nothing in a cell can end it, start markup or change the words."""
        chance = random.Random(8)
        for number in range(300):
            said = [["".join(chance.choice(self.NASTY) for _ in range(chance.randint(1, 5))) for _ in range(2)] for _ in range(2)]
            said = [[" ".join(x.split()) or "x" for x in row] for row in said]
            made = Table(("name", "meaning"), [(((Part("code", a),),), ((Part("text", b),),)) for a, b in said], "a.py", ("a.py",))
            for page, kind in ((False, "text/markdown"), (True, "text/html")):
                with self.subTest(number=number, page=page, said=said):
                    whole = written(made, "t", "product/a.py", show="options", tag="en", words=WORDS["en"], page=page)
                    document = read(f"\n{whole}\n".encode(), kind, "a")
                    cells = [b.text.strip() for b in document.blocks if b.form == "cell"][2:]
                    self.assertEqual(cells, [x for row in said for x in row])
                    (region,), wrong = regions(document)
                    self.assertEqual((region.edited, region.empty, wrong), (False, False, []))

    def test_characters_that_nobody_sees_become_visible(self):
        made = Table(("name", "value"), [(((Part("code", "a\u202eb\nc"),),), ((Part("text", "x\u2066y\x07"),),))], "a.py", ("a.py",))
        for page in (False, True):
            whole = written(made, "t", "product/a.py", show="values", tag="en", words=WORDS["en"], page=page)
            self.assertIn("a[U+202E]b\\nc", whole)
            self.assertIn("x[U+2066]y[U+0007]" if page else "x\\[U+2066\\]y\\[U+0007\\]", whole)

    def test_an_odd_file_name_stays_inside_the_marker(self):
        made = Table(("name",), [(((Part("code", "a"),),),)], "a", ("a",))
        whole = written(made, "t", "product/my --> file%.py", show="rows", tag="en", words=WORDS["en"], page=False)
        self.assertIn("from product/my%20%2D%2D%3E%20file%25.py sha256:", whole)
        self.assertEqual(len(regions(read(whole.encode(), "text/markdown", "a"))[0]), 1)

    def test_every_word_exists_in_both_languages(self):
        self.assertEqual(WORDS["en"].keys(), WORDS["ar"].keys())
        for name, text in WORDS["ar"].items():
            self.assertEqual(text.count("{"), WORDS["en"][name].count("{"), name)

    def test_arabic_and_other_languages(self):
        found = table(view({"cli.py": PROGRAM}), spec(command="records export", columns=("name", "default", "allowed")), [SUPPORT])
        lines = markdown(found, tag="ar-EG")
        self.assertEqual((lines[2], lines[5], lines[6]), ("| الخيار | القيمة الافتراضية | القيم المسموح بها |", "| `--days`، `-d` | `30` | `1` على الأقل |", "| `--plan` | `basic` | `basic`، `regulated` |"))
        with self.assertRaisesRegex(InvalidInput, "words.fr has no word for option"):
            markdown(found, tag="fr")
        own = words_for("fr-CA", {"fr": {"option": "Option", "default": "Défaut"}, "fr-CA": {"default": "Valeur par défaut"}})
        self.assertEqual(own, {"option": "Option", "default": "Valeur par défaut"})

    def test_alignment_is_no_change(self):
        plain = "\n| Option | Default |\n| --- | --- |\n| `--days` | `30` |\n"
        self.assertEqual(fingerprint(plain), fingerprint("| Option   | Default |\r\n| -------- | ------- |\r\n| `--days` | `30`    |"))
        self.assertNotEqual(fingerprint("| `a b` |"), fingerprint("| `a  b` |"), "spaces in code belong to it")
        for other in (plain.replace("30", "31"), plain.replace("`30`", "30"), plain.replace("--days", "--  days"), plain + "| x | y |\n"):
            self.assertNotEqual(fingerprint(plain), fingerprint(other))


class MarkerTests(unittest.TestCase):
    def found(self, page: str) -> tuple[list[str], list[tuple[int, str]]]:
        good, wrong = regions(read(page.encode(), "text/markdown", "a.md"))
        return [f"{x.id}:{x.line}" for x in good], wrong

    def test_only_real_markers_count(self):
        first, last = "<!-- kazproof:reference a -->", "<!-- kazproof:end a -->"
        for page, good, wrong in (
                (f"{first}\n{last}\n", ["a:1"], []), (f"- x\n\n  {first}\n  {last}\n", ["a:3"], []), (f"```\n{first}\n{last}\n```\n\nSee `{first}`.\n", [], []),
                (f"{first}\n\ntext\n", [], [(1, "the table a has no end")]), (f"{last}\n", [], [(1, "the end of a has no beginning")]),
                (f"{first}\n{first}\n{last}\n", ["a:2"], [(1, "the table a has no end")]), (f"{first}\n<!-- kazproof:end b -->\n{last}\n", ["a:1"], [(2, "the end of b has no beginning")]),
                (f"Text {first}\n{last}\n", [], [(2, "the end of a has no beginning")]), ("<!-- kazproof:table a -->\n", [], [(1, "nobody knows the marker kazproof:table a")]),
                (f"{first} text\n{last}\n", [], [(1, "a marker has to stand on a line of its own"), (2, "the end of a has no beginning")])):
            with self.subTest(page):
                self.assertEqual(self.found(page), (good, wrong))


class ReferenceTests(ProjectCase):
    REFERENCES = ('\n[[references]]\nid = "options"\nsource = "product"\ncommand = "records export"\n\n[[references]]\nid = "retention"\nsource = "product"\npath = "settings.toml"\nkey = "retention"\n'
                  '\n[[internal]]\nid = "support"\nnames = ["records export --probe"]\nreason = "Only the support team uses it"\n')
    PAGE = "# Export\n\n<!-- kazproof:reference options -->\n<!-- kazproof:end options -->\n\nMore text.\n"
    OTHER = "# Retention\r\n\r\n- Settings\r\n\r\n  <!-- kazproof:reference retention -->\r\n  <!-- kazproof:end retention -->\r\n"

    def setUp(self):
        super().setUp()
        self.write("product/cli.py", PROGRAM)
        self.write("product/settings.toml", SETTINGS)
        self.write("help/export.md", self.PAGE)
        self.write("help/ar/export.md", self.PAGE.replace("Export", "التصدير"))
        self.write("help/retention.md", b"\xef\xbb\xbf" + self.OTHER.encode())
        self.set(self.REFERENCES)
        self.cli("init", self.config)
        self.cli("snapshot", self.config)

    def set(self, references: str) -> None:
        self.configure(source_toml("help", extra='locales = { ar = ["ar/**"] }'), source_toml("product", role="behavior"), rules=references)

    def states(self, *args: object, code: int = 1) -> dict[str, str]:
        self.found = self.run_json("reference", self.config, *args, code=code)
        return {f"{x['place'].partition('/')[2]} {x['reference']}": x["state"] for x in self.found["result"]["tables"]}

    def use(self) -> None:
        """Apply the patches as a person would, and capture the pages again."""
        for source, text in self.found["result"]["patches"].items():
            for item in patch.parse(text):
                path = self.base / source / item.path
                path.write_bytes(patch.apply(item, path.read_bytes().decode("utf-8")).encode("utf-8"))
        self.cli("snapshot", self.config)

    def fill(self) -> None:
        self.states()
        self.use()
        self.assertEqual(set(self.states(code=0).values()), {"current"})

    def test_from_an_empty_place_to_a_current_table(self):
        before = {p: p.read_bytes() for p in self.base.rglob("*") if p.is_file()}
        self.assertEqual(self.states(), {"export.md options": "empty", "ar/export.md options": "empty", "retention.md retention": "empty"})
        self.assertEqual({p: p.read_bytes() for p in self.base.rglob("*") if p.is_file()}, before, "neither the pages nor the state")
        self.use()
        self.assertEqual(set(self.states(code=0).values()), {"current"})
        self.assertEqual(self.found["result"]["patches"], {})
        raw = (self.base / "help/retention.md").read_bytes()
        self.assertTrue(raw.startswith(b"\xef\xbb\xbf# Retention\r\n"))
        self.assertEqual((raw.count(b"\n"), raw.count(b"\r\n")), (13, 13))
        self.assertIn("\r\n  | `trial.days` | `7.5` |\r\n\r\n  <!-- kazproof:end retention -->\r\n", raw.decode("utf-8"))
        arabic = (self.base / "help/ar/export.md").read_text(encoding="utf-8")
        self.assertIn("| الخيار | القيمة الافتراضية |\n", arabic)
        self.assertNotIn("Overwrite", arabic, "the product describes its options in English")

    def test_the_table_says_where_it_comes_from(self):
        self.fill()
        row = next(x for x in self.found["result"]["references"] if x["id"] == "options")
        self.assertEqual((row["stated_in"], row["rows"], row["places"]), ("cli.py", 6, ["help/ar/export.md", "help/export.md"]))
        self.assertEqual([x["name"] for x in row["left_out"]], ["records export --trace", "records export --probe"])
        self.assertEqual([x["path"] for x in row["files"]], ["cli.py"])
        self.assertTrue(row["snapshot"].startswith("snapshot:") and row["revision"])
        self.assertRegex((self.base / "help/export.md").read_text(encoding="utf-8"), r"<!-- kazproof:reference options from product/cli\.py sha256:[0-9a-f]{16} -->")

    def test_another_workspace_makes_the_same_table(self):
        first = (self.states(), self.found["result"]["patches"])
        self.cli("init", self.config, "--state-dir", self.base / "again")
        self.cli("snapshot", self.config, "--state-dir", self.base / "again")
        self.assertEqual((self.states("--state-dir", self.base / "again"), self.found["result"]["patches"]), first)

    def test_a_change_of_the_product(self):
        self.fill()
        self.write("product/cli.py", PROGRAM.replace("default=30", "default=14"))
        self.cli("snapshot", self.config)
        self.assertEqual(self.states(), {"export.md options": "outdated", "ar/export.md options": "outdated", "retention.md retention": "current"})
        text = self.found["result"]["patches"]["help"]
        self.assertIn("-| `--days`, `-d` | `30` | Days \\| that are kept |\n", text)
        self.assertIn("+| `--days`, `-d` | `14` | Days \\| that are kept |\n", text)
        self.use()
        self.assertEqual(set(self.states(code=0).values()), {"current"})
        self.write("product/settings.toml", SETTINGS.replace("days = 30", "days = 14"))
        self.cli("snapshot", self.config)
        self.assertEqual(self.states("options", code=0), {"export.md options": "current", "ar/export.md options": "current"})
        self.assertEqual(self.states("retention"), {"retention.md retention": "outdated"})

    def test_an_edit_by_hand_is_kept(self):
        self.fill()
        path = self.base / "help/export.md"
        path.write_bytes(path.read_bytes().replace(b"Overwrite the file", b"Replace the file"))
        self.cli("snapshot", self.config)
        self.assertEqual((self.states()["export.md options"], self.found["result"]["patches"]), ("edited", {}))
        self.assertIn("left alone", self.cli("reference", self.config, code=1))
        self.states("--edited")
        self.assertIn("-| `--force` | off | Replace the file |\n+| `--force` | off | Overwrite the file |\n", self.found["result"]["patches"]["help"])

    def test_tools_may_align_the_table(self):
        self.fill()
        path = self.base / "help/export.md"
        path.write_bytes(path.read_bytes().replace(b"| --- | --- | --- |", b"|:---|---|---|").replace(b"| `--force` |", b"| `--force`      |"))
        self.cli("snapshot", self.config)
        self.assertEqual(self.states()["export.md options"], "edited", "another alignment of a column is an edit")
        path.write_bytes(path.read_bytes().replace(b"|:---|---|---|", b"| -------- | --------- | ------ |"))
        self.cli("snapshot", self.config)
        self.assertEqual(self.states(code=0)["export.md options"], "current")

    def test_a_source_that_is_not_understood(self):
        self.fill()
        self.write("product/cli.py", PROGRAM.replace("default=30", "default=load()").replace("import argparse, os", "import argparse, os\nfrom elsewhere import load"))
        self.cli("snapshot", self.config)
        self.assertEqual(self.states(code=3), {"export.md options": "unavailable", "ar/export.md options": "unavailable", "retention.md retention": "current"})
        self.assertEqual((self.found["completeness"], self.found["result"]["patches"]), ("partial", {}))
        self.assertIn("--days: its default is", self.cli("reference", self.config, code=3))

    def test_places_that_need_a_person(self):
        self.write("help/export.md", self.PAGE.replace("options", "option") + "\n<!-- kazproof:reference options -->\n")
        self.write("help/ar/export.md", "# التصدير\n")
        self.write("help/retention.md", self.OTHER.encode("utf-16"))
        self.cli("snapshot", self.config)
        self.assertEqual(self.states(code=3), {"export.md option": "unknown", "export.md None": "broken", "retention.md retention": "empty"})
        self.assertEqual([(x["place"], x["reason"]) for x in self.found["result"]["unread"]], [("help/retention.md", "it is not UTF-8, so a patch cannot describe it")])
        shown = self.cli("reference", self.config, code=3)
        for part in ("help/export.md:3  option is not described in the project file", "help/export.md:8  A marker cannot be read, the table options has no end", "options stands in no page"):
            self.assertIn(part, shown)

    def test_a_reference_that_no_page_shows(self):
        self.write("help/retention.md", "# Retention\n")
        self.cli("snapshot", self.config)
        self.states()
        self.use()
        self.assertEqual(set(self.states(code=1).values()), {"current"}, "every table is right, and one is missing")
        self.assertIn("retention stands in no page", self.cli("reference", self.config, code=1))

    def test_what_a_site_shows_is_not_written(self):
        """The published copy has the same markers. Publishing the page again changes it."""
        self.write("site/export.html", f"<h1>Export</h1>\n{self.PAGE.partition(chr(10) * 2)[2]}")
        self.configure(source_toml("help", extra='locales = { ar = ["ar/**"] }'), source_toml("site"), source_toml("product", role="behavior"),
                       rules=self.REFERENCES + '\n[[sites]]\nid = "help"\nsource = "help"\nrendered = "site"\npages = [{ from = "{page}.md", to = "{page}.html" }]\n')
        self.cli("snapshot", self.config)
        self.assertEqual({x["place"].partition("/")[0] for x in self.run_json("reference", self.config, code=1)["result"]["tables"]}, {"help"})

    def test_a_language_without_words(self):
        self.write("help/fr/export.md", self.PAGE)
        self.write("project.toml", (self.base / "project.toml").read_text(encoding="utf-8").replace('locales = { ar = ["ar/**"] }', 'locales = { ar = ["ar/**"], fr = ["fr/**"] }').replace('["en", "ar"]', '["en", "ar", "fr"]'))
        self.cli("snapshot", self.config)
        self.assertEqual(self.states(code=3)["fr/export.md options"], "unavailable")
        self.assertIn("words.fr has no word for option", self.cli("reference", self.config, code=3))
        self.write("project.toml", (self.base / "project.toml").read_text(encoding="utf-8").replace('command = "records export"\n', 'command = "records export"\nwords.fr = { option = "Option", default = "Valeur par défaut", required = "obligatoire", unset = "non définie", off = "non", "," = ", " }\n'))
        self.assertEqual(self.states()["fr/export.md options"], "empty")
        self.assertIn("+| `--force` | non |\n", self.found["result"]["patches"]["help"])

    def test_the_folder_and_the_arguments(self):
        shown = self.cli("reference", self.config, "--output", self.base / "patches", code=1)
        self.assertIn("Wrote help.patch to patches", shown)
        self.assertEqual((self.base / "patches/help.patch").read_bytes().decode("utf-8"), self.run_json("reference", self.config, code=1)["result"]["patches"]["help"])
        for args, why in ((("--output", self.base / "help" / "x"), "overlaps with the source help"), (("option",), "has no reference option, it has options, retention")):
            self.cli("reference", self.config, *args, code=2)
            self.assertIn(why, self.stderr)
        self.set("")
        self.cli("reference", self.config, code=2)
        self.assertIn("has no [[references]]", self.stderr)

    def test_settings_that_make_no_sense(self):
        start = '\n[[references]]\nid = "a"\nsource = "product"\n'
        for text, why in (('command = "x"\npath = "a.toml"', "either command or path"), ("", "either command or path"), ('command = " "', "expected a command"), ('path = "*.toml"', "expected one file"), ('command = "x"\nkey = "a"', "expected a key in the file"),
                          ('path = "a.toml"\nkey = "a["', "references\\[0\\].key"), ('command = "x"\nshow = "rows"', "options or commands"), ('command = "x"\ncolumns = ["price"]', "unknown column price, expected name"), ('command = "x"\ncolumns = []', "nonempty list"),
                          ('command = "x"\ncolumns = ["name", "name"]', "different names"), ('command = "x"\nwords = { fr = "x" }', "table of words"), ('command = "x"\ntitle = "x"', "unknown key")):
            with self.subTest(text):
                self.set(start + text + "\n")
                self.cli("doctor", self.config, code=2)
                self.assertRegex(self.stderr, why)
        self.set(start.replace("product", "none") + 'command = "x"\n')
        self.cli("doctor", self.config, code=2)
        self.assertIn("unknown source", self.stderr)

    def test_the_audit_reads_the_table_like_any_text(self):
        """The table is checked against the product on its own. A correction leaves the table to its generator."""
        self.write("help/export.md", self.PAGE.replace("# Export", "# records export"))
        self.cli("snapshot", self.config)
        self.fill()
        self.cli("extract", self.config, code=None)
        verdicts = self.run_json("audit", self.config, code=None)["result"]["state"]["verdicts"]
        self.assertEqual(("contradicted" in verdicts, verdicts["supported"] >= 8), (False, True), verdicts)
        self.write("product/cli.py", PROGRAM.replace("default=30", "default=14"))
        self.cli("watch", self.config, code=None)
        rows = [p for p in self.result("group", "list", self.config)["proposals"] if any("export.md" in x for x in p["places"])]
        self.assertTrue(rows)
        for row in rows:
            self.cli("group", "confirm", self.config, row["id"], "--reason", "Read it", "--actor", "sam")
            fix = self.run_json("fix", "propose", self.config, row["id"], "--actor", "lee", code=None)["result"]["fix"]
            self.assertEqual({(p["state"], "generated table options" in p["note"]) for p in fix["places"]}, {("unwritten", True)})


if __name__ == "__main__":
    unittest.main()
