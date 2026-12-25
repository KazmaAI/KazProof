"""Pages in two languages find each other by the names of their files. A person sees the pairs first, and only then they are compared."""
from __future__ import annotations

import json
from pathlib import Path
import shutil
import sys
import tomllib
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests")]

from kazproof.app import pairs
from kazproof.project import load_project
from kazproof.sources.naming import Folder, language_of_folder, propose
from support.project import ProjectCase

EN, AR = "# Loans\n\nA book is kept for 30 days.\n", "# الإعارة\n\nيُحتفظ بالكتاب لمدة {} يومًا.\n"
LANG = "{lang}/{page}.md"


class LayoutTests(unittest.TestCase):
    """What the names alone tell."""

    def ways(self, *paths: str, languages: tuple[str, ...] = ("en", "ar")) -> tuple[list[tuple[str, str]], dict[str, str]]:
        found = propose([Folder("docs", paths)], languages).rows
        self.assertLessEqual(len(found), 1)
        return ([(w["from"], w["to"]) for w in found[0]["pages"]], found[0].get("names", {})) if found else ([], {})

    def test_usual_layouts(self):
        for paths, ways, names in (
                (("en/x.md", "ar/x.md"), [(LANG, LANG)], {}),
                (("x.md", "ar/x.md", "b/y.md", "ar/b/y.md"), [("{page}.md", LANG)], {}),
                (("x.en.md", "x.ar.md"), [("{page}.{lang}.md",) * 2], {}),
                (("x.md", "x.ar.md"), [("{page}.md", "{page}.{lang}.md")], {}),
                (("English/x.md", "Arabic/x.md"), [(LANG, LANG)], {"en": "English", "ar": "Arabic"}),
                (("English/x.md", "عربي/x.md"), [(LANG, LANG)], {"en": "English", "ar": "عربي"}),
                (("x.md", "العربية/x.md"), [("{page}.md", LANG)], {"ar": "العربية"}),
                (("a_EN.docx", "a_AR.docx"), [("{page}_{lang}.docx",) * 2], {"en": "EN", "ar": "AR"}),
                (("a.docx", "a (Arabic).docx"), [("{page}.docx", "{page} ({lang}).docx")], {"ar": "Arabic"}),
                (("en_a.md", "ar_a.md"), [("{lang}_{name}.md",) * 2], {}),
                (("docs/a.md", "docs-ar/a.md"), [("docs/{page}.md", "docs-{lang}/{page}.md")], {}),
                (("en/a.en.md", "ar/a.ar.md"), [("{lang}/{page}.en.md", "{lang}/{page}.ar.md")], {}),
                (("en-US/a.md", "ar-SA/a.md"), [(LANG, LANG)], {"en": "en-US", "ar": "ar-SA"}),
                (("g/a.md", "g/ar/a.md", "h/b.md"), [("g/{page}.md", "g/{lang}/{page}.md")], {}),
                (("help/en/a.md", "help/ar/a.md", "web/en/i.html", "web/ar/i.html"), [("{one}/{lang}/{page}.html",) * 2, ("{one}/{lang}/{page}.md",) * 2], {})):
            with self.subTest(paths=paths):
                self.assertEqual(self.ways(*paths), (ways, names))

    def test_what_is_no_pair(self):
        """Letters at the end of a name are only a language if the other page is there, and another ending is another document."""
        for paths in (("war_ar.docx", "solar.docx"), ("a.md", "ar/b.md"), ("a.md", "a.ar.docx"), ("a.md", "b.md"), ("ar.md", "a.md"), ()):
            self.assertEqual(self.ways(*paths), ([], {}), paths)

    def test_a_word_behind_the_letters_is_no_region(self):
        for path, sure in (("ar-SA/x.md", True), ("ar-Arab/x.md", True), ("AR-Rent/x.md", False), ("ar_docs/x.md", False)):
            self.assertEqual(bool(propose([Folder("docs", (path,))], ("en", "ar")).locales), sure, path)
        self.assertEqual(self.ways("en_docs/x.md", "ar_docs/x.md")[0], [("{lang}_docs/{page}.md",) * 2])

    def test_other_languages_and_another_main_one(self):
        self.assertEqual(self.ways("en/x.md", "ar/x.md", languages=("ar", "en")), ([(LANG, LANG)], {}))
        row, = propose([Folder("docs", ("x.md", "ar/x.md", "French/x.md"))], ("en", "ar", "fr")).rows
        self.assertEqual((row.get("languages"), row["names"], row["pages"]), (None, {"fr": "French"}, [{"from": "{page}.md", "to": LANG}]))
        row, = propose([Folder("docs", ("en/x.md", "ar/x.md"))], ("en", "ar", "fr")).rows
        self.assertEqual(row["languages"], ["ar"])

    def test_two_folders(self):
        for first, second, way in ((Folder("a", ("x.md", "b/y.md", "z.md")), Folder("b", ("x.md", "b/y.md"), "ar"), "{page}.md"), (Folder("a", ("x.en.md",), "en"), Folder("b", ("x.ar.md",), "ar"), "{page}.{lang}.md")):
            row, = propose([first, second], ("en", "ar")).rows
            self.assertEqual((row["source"], row["versions"], row["pages"]), ("a", "b", [{"from": way, "to": way}]))
        self.assertEqual(propose([Folder("a", ("x.md",)), Folder("b", ("x.md",))], ("en", "ar")).rows, [], "nothing says that one of them is Arabic")

    def test_the_name_of_the_folder_itself(self):
        for path, tag in (("C:/work/Arabic", "ar"), ("/home/kim/help/ar", "ar"), ("/home/kim/ar/help", "ar"), ("C:/x/كتيبات عربي", "ar"), ("C:/x/English", "en"), ("C:/ar/x/help", ""), ("C:/solar/help", "")):
            self.assertEqual(language_of_folder(path.split("/")), tag, path)


class PairCase(ProjectCase):
    def setUp(self):
        super().setUp()
        self.here, self.allowed = self.base / "check", self.base / "allowed.toml"
        self.config = self.here / "project.toml"

    def pages(self, *paths: str, days: int = 14) -> None:
        for path in paths:
            self.write(f"help/{path}", AR.format(days) if "ar" in path or "عربي" in path or "Arabic" in path else EN)

    def new(self, *more: object, documents: tuple[str, ...] = ("",), code: int = 0):
        given = [x for d in documents for x in ("--documents", f"{d.partition('=')[0]}={self.base / 'help' / d.partition('=')[2]}" if "=" in d else self.base / "help" / d)]
        return self.run_json("new", self.here, *given, "--language", "en", "--language", "ar", "--permissions", self.allowed, *more, code=code)

    def refused(self, *words: object) -> None:
        self.cli(*words, code=2)

    def pairs(self, *more: object, code: int = 0) -> dict:
        return self.run_json("settings", "pairs", self.config, "--permissions", self.allowed, *more, code=code)["result"]


class NewTests(PairCase):
    def test_the_trial_shows_them_and_nothing_is_paired_without_an_answer(self):
        self.pages("en/a.md", "ar/a.md", "en/b.md", "ar/c.md")
        found = self.new("--dry-run")["result"]["pairs"]
        said, = found["languages"]
        self.assertEqual((found["found"], found["taken"], {k: said[k] for k in ("language", "originals", "paired", "without", "alone", "lacking", "extra")}),
                         (True, False, {"language": "ar", "originals": 2, "paired": 1, "without": 1, "alone": 1, "lacking": [{"source": "documents", "path": "en/b.md"}], "extra": [{"source": "documents", "path": "ar/c.md"}]}))
        self.assertEqual(found["rows"][0]["examples"], [{"original": "en/a.md", "version": "ar/a.md"}])
        self.new()
        project = load_project(self.config)
        self.assertEqual((project.translations, project.apart), ((), False))
        self.assertIn("add --pairs yes", self.cli("new", self.base / "other", "--documents", self.base / "help", "--language", "en", "--language", "ar", "--permissions", self.base / "o.toml"))

    def test_yes_compares_them(self):
        self.pages("English/a.md", "عربي/a.md")
        self.assertTrue(self.new("--pairs", "yes")["result"]["pairs"]["taken"])
        found = self.run_json("audit", self.config, "--permissions", self.allowed, code=1)["result"]["state"]
        self.assertEqual(found["versions"], {"contradicted": 1})
        self.assertEqual(self.run_json("compare", self.config, "--permissions", self.allowed, code=None)["diagnostics"], [], "the Arabic page is read as Arabic")

    def test_names_of_several_kinds_in_one_folder(self):
        """A document counts as missing only if it is nowhere, and one in another language is no original."""
        for path in ("tea.md", "cake.md", "deep/sugar.md", "only.md", "fr/tea.md", "fr/milk.md"):
            self.write(f"help/{path}", EN)
        for path in ("ar/tea.md", "cake_ar.md", "deep/sugar (Arabic).md"):
            self.write(f"help/{path}", AR.format(30))
        said = {x["language"]: (x["originals"], x["paired"], x["without"], x["alone"], [y["path"] for y in x["lacking"]]) for x in self.new("--language", "fr", "--pairs", "yes")["result"]["pairs"]["languages"]}
        self.assertEqual(said, {"ar": (4, 3, 1, 0, ["only.md"]), "fr": (4, 1, 3, 1, ["cake.md", "deep/sugar.md", "only.md"])})
        self.cli("snapshot", self.config, "--permissions", self.allowed)
        found = {x["page"]: [y["kind"] for y in x["points"] if y["kind"] in ("page", "origin")] for x in self.run_json("translations", self.config, "--permissions", self.allowed, code=None)["result"]["versions"]}
        self.assertEqual({k for k, v in found.items() if v}, {f"documents/{x}" for x in ("ar/only.md", "fr/cake.md", "fr/deep/sugar.md", "fr/only.md", "fr/milk.md")})
        self.assertLessEqual({f"documents/{x}" for x in ("ar/tea.md", "cake_ar.md", "deep/sugar (Arabic).md", "fr/tea.md")}, found.keys())

    def test_letters_in_a_name_that_mean_no_language(self):
        """`bazar_ar.md` is an English page about a bazar. It gets the sign of a language with the others, and somebody has to hear of it."""
        self.pages("tea.md", "tea_ar.md", "cake_ar.md")
        self.write("help/bazar_ar.md", "# The bazar\n\nYou can return a carpet within 14 days.\n\nWe deliver a carpet on every weekday.\n")
        self.write("help/ar/sugar.md", "# Sugar\n\nA folder says it for sure, so a page that nobody translated is found by the comparison.\n")
        self.new("--pairs", "yes")
        read = lambda: [(x["subject"], x["reason"], x["detail"][:60]) for x in self.run_json("compare", self.config, "--permissions", self.allowed, code=None)["diagnostics"]]  # noqa: E731
        told = [("bazar_ar.md page", "language", "most of it is not written in the letters of ar, name its la")]
        self.assertEqual([(a, b, c[:59]) for a, b, c in read()], told)
        self.write("help/bazar.md", EN)  # Now the letters have a counterpart, and the comparison of both says what is wrong.
        self.assertEqual(read(), [])
        (self.base / "help/bazar.md").unlink()
        self.assertEqual(len(read()), 1)
        text = self.config.read_text(encoding="utf-8")
        line = next(x for x in text.splitlines() if "**/*_ar.*" in x)
        self.write("check/project.toml", text.replace(line, f"{line[:line.rindex(']') + 1]}, en = ['bazar_ar.md']{line[line.rindex(']') + 1:]}"))  # Behind the pattern that fits it as well.
        self.assertEqual(read(), [])
        self.assertEqual({x["language"] for x in self.run_json("statements", self.config, "--path", "bazar_ar.md")["result"]["statements"]}, {"en"})

    def test_no_is_kept(self):
        self.pages("en/a.md", "ar/a.md")
        self.new("--pairs", "no")
        project = load_project(self.config)
        self.assertEqual((project.translations, project.apart), ((), True))
        self.assertTrue(self.pairs()["now"]["declared"])

    def test_two_folders(self):
        self.pages("one/a.md", "Arabic/a.md")
        self.assertIn("ar=", self.cli("new", self.here, "--documents", self.base / "help/one", "--documents", self.base / "help/Arabic", "--language", "en", "--language", "ar", "--permissions", self.allowed, "--dry-run"))
        self.new("--pairs", "yes", documents=("one", "ar=Arabic"))
        spec, = load_project(self.config).translations
        self.assertEqual((spec.source, spec.versions), ("documents", "documents-2"))
        self.assertEqual(self.run_json("audit", self.config, "--permissions", self.allowed, code=1)["result"]["state"]["versions"], {"contradicted": 1})

    def test_documents_that_decide_are_read_in_their_language_and_not_paired(self):
        self.pages("a.md")
        self.write("rules/Arabic/r.md", AR.format(30))
        self.write("rules/r.md", EN)
        found = self.new("--decided-by", self.base / "rules")["result"]["pairs"]
        self.assertFalse(found["found"])
        self.assertIn("**/Arabic/**", next(s for s in load_project(self.config).sources if s.id == "governing").locales["ar"])

    def test_the_main_language_is_the_one_without_a_sign(self):
        """With `x` and `ar/x` in a project that begins with Arabic, nothing fits. The answer names the way out."""
        self.pages("a.md", "ar/a.md")
        words = ("new", self.here, "--documents", self.base / "help", "--language", "ar", "--language", "en", "--permissions", self.allowed)
        self.assertEqual(self.run_json(*words, "--dry-run")["result"]["pairs"]["first"], "en")
        self.assertIn("Name --language en first", self.cli(*words, "--dry-run"))
        self.refused(*words, "--pairs", "yes")
        self.cli(*words)
        self.assertEqual(self.pairs()["first"], "en")
        self.pages("only.md")
        (self.base / "help/ar/a.md").unlink()
        self.assertEqual(self.run_json("new", self.base / "two", *words[2:-1], self.base / "o.toml", "--dry-run")["result"]["pairs"]["first"], "")

    def test_what_is_refused(self):
        self.pages("a.md", "ar/b.md")
        self.refused("new", self.here, "--documents", self.base / "help", "--language", "en", "--language", "ar", "--permissions", self.allowed, "--pairs", "yes")
        self.assertIn("by its name", self.stderr)
        self.assertFalse(self.here.exists())
        self.refused("new", self.here, "--pairs", "yes")
        self.assertIn("--documents", self.stderr)


class SettingsTests(PairCase):
    def test_a_project_that_exists(self):
        self.pages("en/a.md", "ar/a.md")
        self.new()
        before = self.config.read_bytes()
        found = self.pairs()
        self.assertEqual((found["now"]["declared"], found["now"]["languages"][0]["paired"], found["found"]["languages"][0]["paired"], self.config.read_bytes()), (False, 0, 1, before))
        self.assertTrue(self.pairs("--take", "--dry-run")["changed"])
        self.assertEqual(self.config.read_bytes(), before)
        self.assertTrue(self.pairs("--take")["written"])
        found = self.pairs()
        self.assertEqual((found["now"]["languages"][0]["paired"], found["found"]), (1, None))
        self.refused("settings", "pairs", self.config, "--permissions", self.allowed, "--take")
        self.pairs("--none")
        self.assertEqual((load_project(self.config).translations, load_project(self.config).apart), ((), True))
        self.pairs("--take")
        self.assertEqual([x.id for x in load_project(self.config).translations], ["documents"])

    def test_the_names_of_a_language_come_with_it(self):
        """A page that was read as English until now is read as Arabic afterwards, and the patterns of the person stay."""
        self.write("project/docs/English/a.md", EN)
        self.write("project/docs/Arabic/a.md", AR.format(14))
        self.config = self.base / "project/project.toml"
        self.config.write_text('schema = 1\nproject = "p"\nlanguages = ["en", "ar"]\nas_of = "2027-07-01T00:00:00Z"\n\n[[sources]]\nid = "docs"\nkind = "files"\nroot = "docs"\nrole = "publication"\nlocales = { ar = ["old/**"] } # mine\n', encoding="utf-8")
        self.run_json("settings", "pairs", self.config, "--take")
        data = tomllib.loads(self.config.read_text(encoding="utf-8"))
        self.assertEqual((data["sources"][0]["locales"], data["translations"][0]["names"]), ({"ar": ["old/**", "**/Arabic/**"]}, {"en": "English", "ar": "Arabic"}))
        self.assertIn("# mine", self.config.read_text(encoding="utf-8"))

    def test_a_row_of_a_person_is_measured_before_it_is_written(self):
        self.pages("en/a.md", "en/b.md", "ar/a.md")
        self.new()
        row = {"at": "translations", "add": {"id": "x", "source": "documents", "pages": [{"from": LANG, "to": LANG}]}}
        tried = self.pairs("--edit", json.dumps([row]))["tried"]["rows"][0]
        self.assertEqual((tried["originals"], tried["paired"], tried["lacking"]), (2, 1, ["en/b.md"]))
        self.refused("settings", "pairs", self.config, "--edit", json.dumps([{"at": "translations", "add": {"id": "x", "source": "documents", "pages": [{"from": "{page}.md", "to": "{page}.md"}]}}]))

    def test_a_name_that_only_the_person_knows(self):
        """The page of an entry is read in the language that the entry names, or its sentences would not be understood."""
        self.pages("en/a.md", "arabisch/b/a.md")
        self.write("help/x/seite.sprache2.md", AR.format(3))
        self.write("help/x/seite.md", EN)
        self.new()
        for number, (row, pattern) in enumerate((({"pages": [{"from": LANG, "to": LANG}], "names": {"ar": "arabisch"}}, "arabisch/**/*.md"), ({"pages": [{"from": "{page}.md", "to": "{page}.sprache2.md"}]}, "**/*.sprache2.md"))):
            (self.base / "help/en/b").mkdir(exist_ok=True)
            self.write("help/en/b/a.md", EN)
            tried = self.pairs("--edit", json.dumps([{"at": "translations", "add": {"id": "x", "source": "documents", **row}}]))["tried"]
            self.assertEqual((tried["rows"][0]["paired"], tried["languages"][0]["paired"], tried["edits"][-1]["to"][-1]), (1, 1, pattern), number)

    def test_only_new_pairs_are_proposed(self):
        self.pages("en/a.md", "ar/a.md")
        self.new("--pairs", "yes")
        self.pages("b.md", "b.ar.md")
        found = self.pairs()["found"]
        self.assertEqual(([x["id"] for x in found["translations"]], found["languages"][0]["paired"]), (["documents-2"], 2))

    def test_a_folder_that_nobody_may_open_is_named(self):
        self.pages("en/a.md", "ar/a.md")
        self.new()
        self.assertEqual(self.run_json("settings", "pairs", self.config)["result"]["now"]["unknown"], ["documents"])

    def test_a_large_folder_does_not_end_without_a_word(self):
        self.pages("en/a.md", "ar/a.md")
        self.new()
        with patch.object(pairs, "MOST", 1):
            self.assertEqual(self.pairs()["now"]["more"], ["documents"])



class MainLanguageTests(ProjectCase):
    """What has no sign in its name is read in the main language. The program tells with which one more pages find their counterpart, and a person decides."""

    HELP = [f"{tag}/{n}.md" for tag in ("en", "ar") for n in range(3)]
    LONG = EN + "\nMembers of the library can keep every other book for another week.\n"  # A short English text says too little against Arabic.

    def folders(self, *paths: str) -> list[object]:
        for path in paths:
            self.write(f"docs/{path}", AR.format(30) if "ar" in path.replace(".md", "").split("/") else self.LONG)
        return ["new", self.base / "check", "--documents", self.base / "docs", "--permissions", self.base / "own/p.toml"]

    def orders(self, *paths: str, languages: tuple[str, ...] = ("ar", "en")) -> tuple[dict[str, int], str]:
        self.write("docs/old", "")
        shutil.rmtree(self.base / "docs")
        found = self.run_json(*self.folders(*paths), *(y for x in languages for y in ("--language", x)), "--dry-run")["result"]["pairs"]
        return found["orders"], found["first"]

    def test_the_language_with_which_most_pages_find_their_counterpart(self):
        """The case of a shop: a help with `en/x` and `ar/x`, and a website with `x` and `ar/x`."""
        website = [y for n in range(2) for y in (f"web/{n}.md", f"web/ar/{n}.md")]
        self.assertEqual(self.orders(*(f"help/{x}" for x in self.HELP), *website), ({"ar": 3, "en": 5}, "en"))
        self.assertEqual(self.orders(*(f"help/{x}" for x in self.HELP), *website, languages=("en", "ar")), ({"en": 5, "ar": 3}, ""))
        self.assertEqual(self.orders(*(f"help/{x}" for x in self.HELP), "web/a.md", "web/en/a.md", languages=("en", "ar")), ({"en": 3, "ar": 4}, "ar"))
        for alike in (self.HELP, ["page_en.md", "page_ar.md"], ["a.en.md", "a.ar.md", "note.md"]):  # These pair with any order, so nobody is asked anything.
            self.assertEqual({self.orders(*alike, languages=x)[1] for x in (("en", "ar"), ("ar", "en"))}, {""}, alike)
        said = self.cli(*self.folders(*self.HELP, *website), "--language", "ar", "--language", "en", "--dry-run")
        self.assertIn("With en as the main language", said)

    def made(self, *languages: str) -> None:
        self.cli(*self.folders(*self.HELP, "web/a.md", "web/ar/a.md"), *(y for x in languages for y in ("--language", x)), "--pairs", "yes")
        self.config = self.base / "check/project.toml"
        self.allowed = ("--permissions", self.base / "own/p.toml")

    def checked(self) -> dict[str, tuple[str, str]]:
        self.cli("compare", self.config, *self.allowed, code=None)
        self.cli("audit", self.config, *self.allowed, code=None)
        return {x["path"]: (x["read"], x["next"]) for x in self.result("settings", "languages", self.config, *self.allowed)["misread"]}

    def test_another_main_language_leaves_no_document_unread(self):
        """The former main language had no signs of its own in the project, because every other document counted as it. Without them its documents would be read in the new one."""
        self.made("ar", "en")
        self.assertEqual(self.checked(), {"web/a.md": ("ar", "ar")})
        found = self.result("settings", "languages", self.config, *self.allowed)
        self.assertEqual((found["first"], found["orders"]), ("en", {"ar": 3, "en": 4}))
        self.assertIn("--main en", self.cli("settings", "languages", self.config, *self.allowed))
        before = self.config.read_bytes()
        self.assertEqual(self.result("settings", "languages", self.config, "--main", "en", "--dry-run", *self.allowed)["effects"], ["sources", "languages", "comparisons"])
        self.assertEqual(self.config.read_bytes(), before)
        self.assertIn("again", self.cli("settings", "languages", self.config, "--main", "en", *self.allowed))
        project = load_project(self.config)
        self.assertEqual((project.languages, project.sources[0].locales["ar"][:2]), (("en", "ar"), ("**/ar/**", "**/*.ar.*")))
        self.assertEqual(self.checked(), {})
        self.cli("settings", "pairs", self.config, "--take", *self.allowed)
        line, = self.pairs()["now"]["languages"]
        self.assertEqual((line["original"], line["paired"], line["without"]), ("en", 4, 0))

    def pairs(self) -> dict:
        return self.result("settings", "pairs", self.config, *self.allowed)

    def test_a_document_gets_its_own_language(self):
        """Its whole path counts before every pattern, also before one that is written first."""
        self.made("en", "ar")
        self.write("docs/en/0.md", AR.format(30))
        self.write("docs/ar/1.md", self.LONG)
        self.write("docs/loose=1.md", AR.format(30))
        self.assertEqual(self.checked(), {"en/0.md": ("en", "en"), "loose=1.md": ("en", "en")})  # Nobody doubts a language that a name tells, so the third one can only be told by a person.
        told = self.result("settings", "languages", self.config, "--read", "documents/en/0.md=ar", "--read", "documents/loose=1.md=ar", "--read", "documents/ar/1.md=en", *self.allowed)
        self.assertEqual((told["written"], told["effects"]), (True, ["sources"]))
        self.assertEqual({x["path"]: x["next"] for x in self.result("settings", "languages", self.config, *self.allowed)["misread"]}, {"en/0.md": "ar", "loose=1.md": "ar"})
        self.assertEqual(self.checked(), {})
        read = {x["path"]: x["language"] for x in self.result("documents", self.config)["documents"]}
        self.assertEqual((read["ar/1.md"], read["ar/0.md"], read["en/1.md"], read["en/0.md"]), ("en", "ar", "en", "ar"))
        self.cli("settings", "languages", self.config, "--read", "documents/en/0.md=en", *self.allowed)  # Taken back, nothing of it is left.
        self.assertNotIn("en/0.md", str(load_project(self.config).sources[0].locales["ar"]))

    def test_one_named_document_does_not_stand_for_all_others_of_its_language(self):
        """Somebody set the language of one document before. The other ones of the former main language still need their signs."""
        self.made("en", "ar")
        self.cli("settings", "languages", self.config, "--read", "documents/web/a.md=en", *self.allowed)
        self.cli("settings", "languages", self.config, "--main", "ar", *self.allowed)
        self.assertEqual(load_project(self.config).sources[0].locales["en"], ("web/a.md", "**/en/**", "**/*.en.*"))
        self.assertEqual(self.checked(), {})
        tried = self.result("settings", "languages", self.config, "--main", "en", "--dry-run", *self.allowed)["edits"]
        self.assertEqual([x["at"] for x in tried if "locales" in x["at"]], [], "the signs of the other one stand there already")

    def test_a_language_that_the_project_does_not_have(self):
        self.cli(*self.folders("a.md", "b.md"), "--language", "ar")
        self.config, self.allowed = self.base / "check/project.toml", ("--permissions", self.base / "own/p.toml")
        self.assertEqual(self.checked(), {"a.md": ("ar", "ar"), "b.md": ("ar", "ar")})
        self.cli("settings", "languages", self.config, "--main", "en", *self.allowed)
        self.assertEqual((load_project(self.config).languages, self.checked()), (("en", "ar"), {}))

    def test_what_is_refused(self):
        self.made("en", "ar")
        for words in (["--read", "documents/a.md"], ["--read", "a.md=en"], ["--read", "nothing/a.md=en"], ["--read", "documents/a.md=en", "--main", "en"], ["--main", "x y"]):
            before = self.config.read_bytes()
            self.cli("settings", "languages", self.config, *words, *self.allowed, code=2)
            self.assertEqual(self.config.read_bytes(), before)


if __name__ == "__main__":
    unittest.main()
