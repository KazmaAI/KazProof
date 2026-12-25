"""The first pages of the window: projects, a new check, the folders of this computer, an earlier audit and the example."""
from __future__ import annotations

from dataclasses import replace
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time
import tomllib
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests")]

from kazproof.app import sample, starting
from kazproof.domain.errors import Cancelled, InvalidInput
from kazproof.interfaces import cli
from kazproof.interfaces.window import clouds, home, server
from kazproof.interfaces.window.actions import PROJECT, Context, option, start
from kazproof.permissions import load_permissions
from kazproof.project import load_project
from kazproof.storage.store import Store
from support import archive
from support.browser import CHROME, Browser
from support.project import ProjectCase
from support.window import ALONE, WindowCase

RULES = "# Returns\n\nCustomers can return a parcel within 30 days.\n"
PAGE = "# Returns\n\nCustomers can return a parcel within 14 days.\n"
ARABIC = "# الإعادة\n\nيمكن للعملاء إعادة الطرد خلال 14 يومًا.\n"
NETWORK = ("//server/share/docs", "\\\\server\\share\\docs", "\\\\?\\C:\\docs", "\\\\.\\C:\\docs")
WINDOWS = os.name == "nt"


def link(to: Path, at: Path) -> bool:
    """A junction on Windows, which needs no rights, or a symbolic link."""
    if WINDOWS:
        return subprocess.run(["cmd", "/c", "mklink", "/J", str(at), str(to)], capture_output=True).returncode == 0
    at.symlink_to(to, target_is_directory=True)
    return True


def tree(folder: Path) -> dict[str, bytes | None]:
    return {p.relative_to(folder).as_posix(): p.read_bytes() if p.is_file() else None for p in folder.rglob("*")}


class FolderCase(ProjectCase):
    def setUp(self):
        super().setUp()
        self.docs, self.rules = self.base / "company/help", self.base / "company/policy"
        self.write("company/help/returns.md", PAGE)
        self.write("company/policy/terms.md", RULES)
        self.allowed = self.base / "own/allowed.toml"
        self.check = self.base / "check"

    def new(self, *args: object, code: int = 0) -> str:
        return self.cli("new", self.check, "--permissions", self.allowed, *args, code=code)


class NewCheckTests(FolderCase):
    """`kazproof new` for documents that stay where they are."""

    def test_documents_stay_where_they_are(self):
        before = tree(self.base / "company")
        said = self.new("--documents", self.docs, "--decided-by", self.rules)
        self.assertIn(f"--permissions {self.allowed}", said.replace('"', ""))
        self.assertNotIn("Copy the documents", said)
        self.assertEqual(sorted(p.name for p in self.check.iterdir()), [".kazproof", "project.toml"])
        self.assertIn("governing: at most 30 days", self.cli("compare", self.check / "project.toml", "--permissions", self.allowed, code=1))
        self.assertEqual(tree(self.base / "company"), before)

    def test_the_project_does_not_say_where_they_lie(self):
        self.new("--documents", self.docs, "--decided-by", self.rules)
        text = (self.check / "project.toml").read_text(encoding="utf-8")
        for word in ("company", "help", "policy/", self.base.name):
            self.assertNotIn(word, text.replace("docs/FORMATS.md", ""))
        allowed = load_permissions(self.allowed, "check", self.check)
        self.assertEqual({x.source: x.path for x in allowed.folders}, {"documents": self.docs, "governing": self.rules})
        project = load_project(self.check / "project.toml")
        self.assertEqual([(s.id, s.elsewhere, s.role, s.approval) for s in project.sources], [("documents", True, "publication", "unstated"), ("governing", True, "obligation", "approved")])

    def test_several_folders_and_their_languages(self):
        self.write("company/ar/a.md", ARABIC)
        self.new("--documents", self.docs, "--documents", f"ar={self.base / 'company/ar'}", "--decided-by", f"en={self.rules}", "--language", "en", "--language", "ar")
        project = load_project(self.check / "project.toml")
        self.assertEqual([(s.id, s.language, dict(s.locales)) for s in project.sources], [("documents", None, {"ar": ("**/ar/**", "**/*.ar.*")}), ("documents-2", "ar", {}), ("governing", "en", {})])
        self.assertEqual((project.rules[0].authority, project.rules[0].targets), (("governing",), ("documents", "documents-2")))
        self.assertIn("documents-2/a.md:3", self.cli("compare", self.check / "project.toml", "--permissions", self.allowed, code=1))

    def test_a_folder_here_beside_one_elsewhere(self):
        said = self.new("--decided-by", self.rules)
        self.assertIn("Copy the documents to check into", said)
        self.assertTrue((self.check / "documents").is_dir())
        self.check = self.base / "other"
        self.allowed = self.base / "own/other.toml"
        self.assertIn("Copy the documents that decide", self.new("--documents", self.docs, "--governing"))
        self.assertEqual([(s.id, s.elsewhere) for s in load_project(self.check / "project.toml").sources], [("documents", True), ("governing", False)])

    def test_a_trial_writes_nothing(self):
        before = tree(self.base)
        self.assertIn("Nothing was written", self.new("--documents", self.docs, "--dry-run"))
        self.assertIn("Nothing was written", self.cli("new", self.check, "--dry-run"))
        self.assertIn("Nothing was written", self.cli("new", self.check, "--example", "--dry-run"))
        self.assertEqual(tree(self.base), before)

    def test_what_is_refused_before_anything_is_made(self):
        self.write("company/file.md", PAGE)
        self.write("full/a.txt", "x")
        self.write("own/there.toml", "mine")
        (self.base / "company/help/deep").mkdir()
        before = tree(self.base)
        documents = ("--documents", self.docs)
        for args, said in (
            (("new", self.check, *documents), "name a new file with --permissions"),
            (("new", self.check, "--permissions", self.allowed), "belongs to folders that stay"),
            (("new", self.check, *documents, "--permissions", self.base / "own/there.toml"), "there.toml exists already"),
            (("new", self.check, *documents, "--permissions", self.check / "allowed.toml"), "must lie outside of the project folder"),
            (("new", self.check, *documents, "--permissions", self.docs / "allowed.toml"), "holds only the documents"),
            (("new", self.docs / "check", *documents, "--permissions", self.allowed), "needs a place outside of the documents"),
            (("new", self.docs, *documents, "--permissions", self.allowed), "already holds something"),
            (("new", self.check, *documents, "--decided-by", self.docs, "--permissions", self.allowed), "is named twice"),
            (("new", self.check, *documents, "--decided-by", self.docs / "deep", "--permissions", self.allowed), "lie in each other"),
            (("new", self.check, *documents, "--decided-by", self.docs.parent, "--permissions", self.allowed), "lie in each other"),
            (("new", self.check, "--documents", self.base / "company/file.md", "--permissions", self.allowed), "is a file"),
            (("new", self.check, "--documents", self.base / "nothing", "--permissions", self.allowed), "there is no folder"),
            (("new", self.check, "--documents", "a\nb", "--permissions", self.allowed), "such as a line break"),
            (("new", self.check, "--documents", "x" * 600, "--permissions", self.allowed), "too long"),
            (("new", self.check, *documents, "--language", "a b", "--permissions", self.allowed), "languages"),
            (("new", self.check, *documents, "--name", "a b", "--permissions", self.allowed), "project expected identifier"),
            (("new", self.base / "full"), "already holds something"),
            (("new", self.check, "--example", "--governing"), "brings its own documents"),
            *(((("new", self.check, "--documents", x, "--permissions", self.allowed), "on another computer") for x in NETWORK) if WINDOWS else ()),
            *(((("new", self.base / x), "cannot be the name") for x in ("nul", "a.", "a?b", "com1.txt")) if WINDOWS else ()),
        ):
            with self.subTest(args[1:]):
                self.cli(*args, code=2)
                self.assertIn(said, self.stderr.replace("\n", " "))
                self.assertEqual(tree(self.base), before)

    def test_a_documents_folder_that_would_hold_the_empty_new_one(self):
        (self.docs / "check").mkdir()
        self.check = self.docs / "check"
        self.new("--documents", self.docs, code=2)
        self.assertEqual(list(self.check.iterdir()), [])
        (self.base / "wide/inner").mkdir(parents=True)
        self.check = self.base / "wide"
        self.new("--documents", self.base / "wide/inner", code=2)  # It holds something already, and that is the folder with the documents.
        self.assertEqual(starting.obstacles([self.base / "wide/inner"], self.base / "wide")[-1].kind, "inside")

    def test_links_lead_to_the_folder_behind_them(self):
        at = self.base / "linked"
        if not link(self.docs, at):
            self.skipTest("no links here")
        self.new("--documents", at)
        self.assertEqual(load_permissions(self.allowed, "check", self.check).folders[0].path, self.docs)
        self.cli("compare", self.check / "project.toml", "--permissions", self.allowed)
        self.cli("new", at / "check", "--documents", self.docs, "--permissions", self.base / "own/b.toml", code=2)
        self.assertIn("outside of the documents", self.stderr)
        self.cli("new", self.base / "c", "--documents", self.docs, "--decided-by", at, "--permissions", self.base / "own/b.toml", code=2)
        self.assertIn("named twice", self.stderr)

    def test_names_that_try_to_be_something_else(self):
        for n, name in enumerate(("it's here", "--json", "a = b", "x]] # [", "100% ${HOME}", "وثائق الشركة", *(() if WINDOWS else ('say "hello"', "back\\slash")))):
            with self.subTest(name):
                self.write(f"{name}/returns.md", PAGE)
                self.check, self.allowed = self.base / f"check{n}", self.base / f"own/{n}.toml"
                self.new("--documents", self.base / name)
                found = tomllib.loads(self.allowed.read_text(encoding="utf-8"))["folder"]
                self.assertEqual([Path(x["path"]) for x in found], [self.base / name])
                self.cli("compare", self.check / "project.toml", "--permissions", self.allowed)

    def test_a_failure_leaves_no_permission_behind(self):
        with patch.object(starting, "_write", side_effect=OSError(28, "No space left on device")):
            self.new("--documents", self.docs, code=2)
        self.assertFalse(self.allowed.exists())

    def test_the_example_is_the_one_of_the_guides(self):
        base = ROOT / "examples/journey"
        for name, text in sample.FILES.items():
            self.assertEqual((base / name).read_text(encoding="utf-8"), text, name)
        self.assertEqual({p.relative_to(base).as_posix() for part in ("help", "policy", "product") for p in (base / part).rglob("*") if p.is_file()}, set(sample.FILES))
        self.assertEqual(sample.PROJECT.format(name='"sample-library"', moment='"2027-07-01T00:00:00Z"'), (base / "project.toml").read_text(encoding="utf-8").partition(ALONE)[0])  # The guides show what the rules alone find. In the window an AI can judge the example as well.
        self.cli("new", self.check, "--example")
        self.assertEqual(tree(self.check)["help/en/loans.md"], (base / "help/en/loans.md").read_bytes().replace(b"\r\n", b"\n"))
        self.assertIn("1 agrees, 1 conflict, 1 qualifier", self.cli("compare", self.check / "project.toml", code=1))


class FullDiskTests(FolderCase):
    def test_no_half_file_stays_behind(self):
        """A permission file that was cut off would be in the way of the next try, and nobody could read it."""
        class Full(io.StringIO):
            def write(self, text: str) -> int:
                raise OSError(28, "No space left on device")
        make = Path.open

        def opened(path: Path, mode: str = "r", *given, **more):
            stream = make(path, mode, *given, **more)
            if mode == "x":
                stream.close()
                return Full()
            return stream
        before = tree(self.base)
        with patch.object(Path, "open", opened):
            self.cli("new", self.check, "--documents", self.docs, "--permissions", self.allowed, code=2)
        self.assertEqual({k: v for k, v in tree(self.base).items() if v is not None}, {k: v for k, v in before.items() if v is not None})
        self.new("--documents", self.docs)


class PermitTests(FolderCase):
    """`kazproof permit` says where the folders lie, for a project that somebody else made or that moved."""

    def setUp(self):
        super().setUp()
        self.new("--documents", self.docs, "--decided-by", self.rules)
        self.config, self.other = self.check / "project.toml", self.base / "own/other.toml"

    def folders(self, path: Path) -> dict[str, Path]:
        return {x.source: x.path for x in load_permissions(path, "check", self.check).folders}

    def test_a_new_file(self):
        found = self.result("permit", self.config, "--folder", f"documents={self.docs}", "--permissions", self.other)
        self.assertEqual((found["missing"], self.folders(self.other)), (["governing"], {"documents": self.docs}))
        self.cli("permit", self.config, "--folder", f"governing={self.rules}", "--permissions", self.other)
        self.assertEqual(self.folders(self.other), self.folders(self.allowed))
        self.cli("compare", self.config, "--permissions", self.other, code=1)

    def test_everything_else_in_the_file_stays(self):
        more = '\n# The site\n[[network]]\nsource = "site"\norigins = [\n  "https://help.example",\n]\nuntil = "2999-01-01" # [[folder]]\n'
        text = self.allowed.read_text(encoding="utf-8")
        head, first, second = text.split("[[folder]]")
        self.allowed.write_text(head + "[[folder]]" + first + more.lstrip("\n") + "\n[[folder]]" + second, encoding="utf-8")
        new = self.base / "company/new"
        new.mkdir()
        self.cli("permit", self.config, "--folder", f"documents={new}", "--permissions", self.allowed)
        after = self.allowed.read_text(encoding="utf-8")
        self.assertIn(more, after)
        self.assertTrue(after.startswith(head))
        self.assertEqual(self.folders(self.allowed), {"documents": new, "governing": self.rules})
        self.assertEqual(after.count("[[folder]]"), 3)  # One of them stands in a remark.

    def test_a_folder_that_moved_keeps_the_end_of_its_permission(self):
        """Nobody gets a right without an end by naming another folder. One that is over begins again, because a person says so now."""
        new = self.base / "company/new"
        new.mkdir()
        text = self.allowed.read_text(encoding="utf-8")
        for until, kept in (("2999-01-01", 2999), ("2001-01-01", None)):
            with self.subTest(until=until):
                first, second = text.rsplit("[[folder]]", 1)
                self.allowed.write_text(f'{first.rstrip()}\nuntil = "{until}"\n\n[[folder]]{second}', encoding="utf-8")
                said = self.cli("permit", self.config, "--folder", f"documents={new}", "--permissions", self.allowed)
                ends = {x.source: x.until for x in load_permissions(self.allowed, "check", self.check).folders}
                self.assertEqual((ends["documents"].year if ends["documents"] else None, ends["governing"]), (kept, None))
                self.assertEqual("ends on 2999-01-01" in said, kept is not None)

    def test_a_file_that_changes_meanwhile_is_not_overwritten(self):
        text = self.allowed.read_text(encoding="utf-8")
        with patch.object(starting, "_readable", lambda *given: self.allowed.write_text(text + "# mine\n", encoding="utf-8")):
            self.cli("permit", self.config, "--folder", f"documents={self.docs}", "--permissions", self.allowed, code=2)
        self.assertIn("changed by somebody else", self.stderr)
        self.assertEqual(self.allowed.read_text(encoding="utf-8"), text + "# mine\n")

    def test_a_file_that_cannot_be_taken_apart_stays_as_it_is(self):
        text = f'schema = 1\nproject = "check"\nfolder = [{{ source = "documents", path = "{self.docs.as_posix()}" }}]\n'
        self.other.write_text(text, encoding="utf-8")
        self.cli("permit", self.config, "--folder", f"documents={self.rules}", "--permissions", self.other, code=2)
        self.assertIn("only you can change", self.stderr)
        self.assertEqual(self.other.read_text(encoding="utf-8"), text)

    def test_what_is_refused(self):
        self.write("own/strange.toml", 'schema = 1\nproject = "another"\n')
        before = tree(self.base)
        for folder, file, said in ((f"nobody={self.docs}", self.other, "is no source with elsewhere"), (f"documents={self.base / 'no'}", self.other, "there is no folder"), (f"documents={self.rules}", self.allowed, "overlaps with the source governing"),
                                   (f"documents={self.check}", self.other, "overlaps with the state"), (f"documents={self.base / 'own'}", self.other, "holds only the documents"), (f"documents={self.docs}", self.check / "a.toml", "must lie outside of the project"),
                                   (f"documents={self.docs}", self.base / "own/strange.toml", "belongs to another project"), ("documents", self.other, "NAME=VALUE")):
            with self.subTest(said):
                self.cli("permit", self.config, "--folder", folder, "--permissions", file, code=2)
                self.assertIn(said, self.stderr)
                self.assertEqual(tree(self.base), before)
        self.cli("permit", self.config, "--permissions", self.other, code=2)


class PageCase(WindowCase):
    """The folders of this computer are those of the test, so that no list and no picture shows a real one."""

    def setUp(self):
        super().setUp()
        self.docs, self.rules, self.mine = self.base / "Company/Help", self.base / "Company/Policy", self.base / "Kim"
        self.write("Company/Help/returns.md", PAGE)
        self.write("Company/Policy/terms.md", RULES)
        self.mine.mkdir()
        for target, value in ((start, {"_usual": lambda: {"home": self.mine, "documents": self.base / "Company"}, "_drives": lambda: [self.base]}),):
            stand = patch.multiple(target, **value)
            stand.start()
            self.addCleanup(stand.stop)

    def given(self, **more: object) -> dict[str, object]:
        return {"place": str(self.mine), "name": "My check", "documents": [{"path": str(self.docs)}], "deciding": [{"path": str(self.rules)}], "languages": ["en"], **more}

    def made(self, **more: object) -> dict[str, object]:
        return self.job("projects.new", **self.given(**more))["result"]


class ActionTests(PageCase):
    def test_a_new_check_is_the_command_of_the_console(self):
        plan = self.ask("projects.plan", **self.given())
        self.assertEqual((plan["obstacles"], plan["folder"], plan["project"]), ([], str(self.mine / "My check"), "my-check"))
        self.assertEqual(list(self.mine.iterdir()), [])
        self.assertFalse((self.home.place / home.PERMISSIONS).exists())
        told = self.made()
        self.assertEqual(told["folder"], "My check")
        self.assertEqual([x["id"] for x in self.ask("projects.list")["projects"]], [told["id"]])
        same = self.base / "same/My check"
        self.cli("new", same, "--documents", self.docs, "--decided-by", self.rules, "--language", "en", "--permissions", self.base / "allowed.toml")

        def text(path: Path) -> list[str]:
            return [x for x in path.read_text(encoding="utf-8").splitlines() if not x.startswith("as_of")]
        self.assertEqual(text(self.mine / "My check/project.toml"), text(same / "project.toml"))
        self.assertEqual(Path(plan["permissions"]).read_text(encoding="utf-8"), (self.base / "allowed.toml").read_text(encoding="utf-8"))

    def test_a_person_knows_a_source_by_its_folder(self):
        """The ID stays in the project and in every report, because the names of folders of this computer are private."""
        first, second = self.base / "Kim/Handbook 7", self.base / "Lee/handbook 7"
        for place in (first, second):
            self.write(f"{place.relative_to(self.base).as_posix()}/a.md", PAGE)
        there = self.made(documents=[{"path": str(first)}, {"path": str(second)}])["id"]
        self.assertEqual(self.ask("projects.names", project=there)["names"], {"documents": "Handbook 7 (documents)", "documents-2": "handbook 7 (documents-2)", "governing": "Policy"})
        self.job("projects.first", project=there)
        made = self.job("reports.make", project=there, kind="html", languages=["en"], keep=True)["result"]
        for path in Path(made["folder"]).rglob("*"):
            if path.is_file():
                self.assertNotIn("handbook 7", path.read_text(encoding="utf-8", errors="replace").casefold(), path.name)
        config = Path(self.ask("projects.list")["projects"][0]["path"])
        config.write_text("schema = 1", encoding="utf-8")
        self.assertEqual(self.ask("projects.names", project=there)["names"], {})

    def test_folders_that_are_left_out_are_those_of_the_console(self):
        """What a person leaves out stands in the project, and what nobody said is told and read."""
        for path in ("Help/archive/a.md", "Help/drafts/b.md", "Policy/Old rules/c.md"):
            self.write(f"Company/{path}", RULES)
        words = ["--documents", self.docs, "--decided-by", self.rules, "--language", "en", "--permissions"]
        told = self.cli("new", self.base / "a", *words, self.base / "own/a.toml", "--dry-run")
        self.assertIn(f"--exclude \"{self.rules / 'Old rules'}\"", told)
        self.assertIn("What lies there decides like all others", told)
        self.assertEqual(told.count("looks old or unfinished"), 3)
        made = self.result("new", self.base / "a", *words, self.base / "own/a.toml", "--exclude", self.docs / "archive", "--exclude", self.rules / "Old rules")
        self.assertEqual(made["old"], [{"source": "documents", "folder": "drafts", "documents": 1}])
        sources = {x.id: x.exclude for x in load_project(self.base / "a/project.toml").sources}
        self.assertEqual(sources, {"documents": ("archive/**",), "governing": ("Old rules/**",)})
        there = self.job("projects.new", **self.given(documents=[{"path": str(self.docs), "without": ["archive"]}], deciding=[{"path": str(self.rules), "without": ["Old rules"]}]))["result"]
        self.assertEqual({x.id: x.exclude for x in load_project(Path(there["path"])).sources}, sources)
        self.job("projects.first", project=there["id"])
        found = self.ask("results.documents", project=there["id"], states=["read", "left-out"])["result"]["documents"]
        self.assertEqual({(x["path"].removesuffix("/**").rstrip("/"), x["state"]) for x in found}, {("returns.md", "read"), ("drafts/b.md", "read"), ("terms.md", "read"), ("archive", "left-out"), ("Old rules", "left-out")})
        for wrong in (self.docs, self.mine, self.docs / "nothing", self.docs / "returns.md"):
            self.cli("new", self.base / "b", *words, self.base / "own/b.toml", "--exclude", wrong, code=2)
        self.assertFalse((self.base / "b").exists())

    def test_documents_in_two_languages_are_those_of_the_console(self):
        self.write("Company/Help/ar/returns.md", "# الإرجاع\n\nيمكنك إرجاع المنتج خلال 9 أيام.\n")
        self.write("Company/Help/other.md", PAGE)
        given = {k: v for k, v in self.given(languages=["en", "ar"]).items() if k in ("documents", "deciding", "languages")}
        found = self.ask("folders.pairs", **given)
        self.assertEqual((found["found"], [(x["originals"], x["paired"], x["without"], x["alone"]) for x in found["languages"]]), (True, [(2, 1, 1, 0)]))
        self.assertEqual(list(self.mine.iterdir()), [])
        words = ["new", self.base / "same", "--documents", self.docs, "--decided-by", self.rules, "--language", "en", "--language", "ar", "--permissions", self.base / "allowed.toml"]
        self.assertEqual({k: v for k, v in self.result(*words, "--dry-run")["pairs"].items() if k != "taken"}, found)
        for n, (answer, pairs) in enumerate((("yes", 1), ("no", 0), (None, 0))):
            made = load_project(Path(self.made(name=f"check {n}", languages=["en", "ar"], **({"pairs": answer} if answer else {}))["path"]))
            self.assertEqual((len(made.translations), made.apart), (pairs, answer == "no"))
        self.assertEqual(self.ask("folders.pairs", **{**given, "languages": ["en"]})["found"], False)

    def test_the_folder_keeps_what_was_read_and_the_page_says_so(self):
        """Whoever takes the folder for harmless would hand the text of the documents to others."""
        told = self.made()
        self.job("projects.first", project=told["id"])
        kept = [p.read_bytes() for p in (self.mine / "My check/.kazproof/blobs").rglob("*") if p.is_file()]
        self.assertIn(PAGE.encode("utf-8"), kept)
        for language, protect in (("en", "protect it"), ("ar", "احمِه")):
            texts = TEXTS[language]
            self.assertIn(protect, texts["start.place.text"])
            self.assertIn("OneDrive", texts["start.place.hint"])  # The usual place for documents is often a folder of it. KazProof sends nothing, but that service does.
            for name in ("start.place.text", "start.documents.safe"):
                self.assertNotRegex(texts[name], "none of your documents|never copies|ليس فيه أي من مستنداتك|لا ينسخها")

    def test_the_first_run_is_compare_and_audit(self):
        self.ask("person.set", person="Rana")
        told = self.made()
        self.assertEqual(self.ask("projects.state", project=told["id"])["begun"], False)  # Its database exists already, but nothing was read.
        found = self.job("projects.first", project=told["id"])["result"]
        self.assertEqual((found["points"], found["statements"], found["findings"], found["unread"]), ({"conflict": 1}, 2, 0, 0))
        same = self.base / "same"
        self.cli("new", same, "--documents", self.docs, "--decided-by", self.rules, "--language", "en", "--permissions", self.base / "allowed.toml")
        compared = self.result("compare", same / "project.toml", "--permissions", self.base / "allowed.toml", code=1)
        audited = self.result("audit", same / "project.toml", "--permissions", self.base / "allowed.toml", code=3)
        self.assertEqual({k: n for x in compared["totals"].values() for k, n in x.items() if n}, found["points"])
        self.assertEqual(sum(audited["state"]["occurrences"].values()), found["statements"])
        self.assertEqual(self.ask("projects.state", project=told["id"])["begun"], True)
        with Store.open(load_project(self.mine / "My check/project.toml").state, readonly=True) as store:
            self.assertEqual({x.actor for x in store.events()}, {"Rana"})

    def test_every_command_finds_the_permission_file(self):
        """The rule on which the other areas rely: they name a command, and what this person allowed comes with it."""
        told = self.made()
        config = Path(told["path"])
        self.assertEqual(self.home.permissions(config), self.home.permissions_place(config))
        self.assertEqual(self.window.context({"project": told["id"]}).run("snapshot", PROJECT).completeness, "complete")
        seen = []
        with patch.object(cli.workspace_commands, "execute", seen.append):
            for words in (["audit", PROJECT], ["audit", PROJECT, option("--permissions", "mine.toml")], ["sources", PROJECT], ["new", "x"]):
                cli.pressed(self.home, config, words)
        self.assertEqual([getattr(x, "permissions", "none") for x in seen], [self.home.permissions(config), Path("mine.toml"), "none", None])
        self.assertRaises(InvalidInput, cli.pressed, self.home, None, ["audit", PROJECT])
        self.home.permissions(config).rename(self.base / "gone.toml")
        self.assertIsNone(self.home.permissions(config))
        self.assertEqual(self.window.context({"project": told["id"]}).run("snapshot", PROJECT).completeness, "partial")

    def test_what_a_person_did_not_confirm_is_not_written(self):
        before = tree(self.base)
        self.write("Company/Help/deep/a.md", PAGE)
        (self.mine / "Full").mkdir()
        (self.mine / "Full/a.txt").write_text("x", encoding="utf-8")
        for more, kinds in (({"name": "Full"}, ["full"]), ({"name": ".."}, ["name"]), ({"name": "a/b"}, ["name"]), ({"name": " "}, ["name"]), ({"place": "here"}, ["relative"]), ({"place": str(self.docs)}, ["around"]),
                            ({"documents": [{"path": "docs"}]}, ["relative"]), ({"documents": [{"path": str(self.base / "no")}]}, ["missing"]), ({"documents": [{"path": str(self.docs / "returns.md")}]}, ["file"]),
                            ({"deciding": [{"path": str(self.docs)}]}, ["twice"]), ({"deciding": [{"path": str(self.docs / "deep")}]}, ["overlap"]), ({"documents": [{"path": str(self.base / "a\nb")}]}, ["written"]),
                            ({"documents": [{"path": str(self.home.place)}]}, ["missing"]), ({"documents": [{"path": str(self.docs / ".." / "Policy")}]}, ["twice"]),
                            *((({"documents": [{"path": x}]}, ["network"]) for x in NETWORK) if WINDOWS else ()), *((({"name": x}, ["name"]) for x in ("con", "a:b", "a.")) if WINDOWS else ())):
            with self.subTest(more):
                found = self.ask("projects.plan", **self.given(**more))
                self.assertEqual([x["kind"] for x in found["obstacles"]], kinds)
                self.job("projects.new", state="failed", **self.given(**more))
        self.assertEqual({k for k in tree(self.base) if k not in before and not k.startswith(("home", "Kim/Full", "Company/Help/deep"))}, set())
        self.assertEqual(self.ask("projects.list")["projects"], [])

    def test_a_folder_that_holds_the_settings_of_the_window(self):
        self.ask("person.set", person="Rana")
        self.assertEqual([x["kind"] for x in self.ask("projects.plan", **self.given(documents=[{"path": str(self.home.place)}]))["obstacles"]], ["settings"])

    def test_a_language_that_is_none(self):
        for language in ("--json", "e n", ""):
            self.assertEqual(self.ask("projects.plan", ok=False, **self.given(languages=[language]))["code"], 2)
            self.job("projects.new", state="failed", **self.given(languages=[language]))
        self.assertFalse((self.mine / "My check").exists())

    def test_a_permission_file_of_an_earlier_project_does_not_count(self):
        first = Path(self.made()["path"])
        place = self.home.permissions(first)
        shutil.rmtree(first.parent)
        self.assertEqual(self.ask("projects.plan", **self.given(deciding=[]))["obstacles"], [])
        old = place.read_text(encoding="utf-8")
        self.made(deciding=[])
        self.assertNotIn("governing", place.read_text(encoding="utf-8"))
        self.assertEqual([p.read_text(encoding="utf-8") for p in place.parent.glob("*.earlier-*")], [old])

    def test_the_example(self):
        told = self.job("projects.new", place=str(self.mine), name="Example", example=True)["result"]
        self.cli("new", self.base / "same/Example", "--example")
        one, other = tree(self.mine / "Example"), tree(self.base / "same/Example")
        self.assertEqual({k: v for k, v in one.items() if not k.startswith(".kazproof") and k != "project.toml"}, {k: v for k, v in other.items() if not k.startswith(".kazproof") and k != "project.toml"})
        self.assertEqual(self.job("projects.first", project=told["id"])["result"]["points"], {"conflict": 1, "qualifier": 1, "unclear": 1})
        self.job("projects.new", state="failed", place=str(self.mine), name="Example", example=True)

    def test_which_project_a_path_means(self):
        told = self.made()
        self.write("other.toml", "a = 1")
        folder = Path(told["path"]).parent
        for path, answer in ((told["path"], (told["path"], "")), (folder, (told["path"], "")), (self.mine, ("", "none")), (self.base / "no", ("", "missing")), ("project.toml", ("", "relative")), (self.base / "other.toml", ("", "broken")),
                             *(((x, ("", "network")) for x in NETWORK) if WINDOWS else ())):
            with self.subTest(path):
                found = self.ask("projects.find", path=str(path))
                self.assertEqual((found["path"], found["problem"]), answer)
        if WINDOWS:
            with patch.object(Path, "exists", side_effect=AssertionError("asked")):
                self.assertIn("local project file", self.ask("projects.open", ok=False, path=NETWORK[0])["error"])

    def test_what_is_wrong_with_a_project(self):
        told = self.made()
        self.assertEqual(self.ask("projects.state", project=told["id"])["problem"], "")
        self.docs.rename(self.base / "moved")
        found = self.ask("projects.state", project=told["id"])
        self.assertEqual((found["problem"], [(x["source"], x["problem"]) for x in found["folders"]]), ("folders", [("documents", "missing"), ("governing", "")]))
        self.job("folders.permit", project=told["id"], folders=[{"source": "documents", "path": str(self.base / "moved")}])
        self.assertEqual(self.ask("projects.state", project=told["id"])["problem"], "")
        allowed = self.home.permissions(Path(told["path"])).read_bytes()
        for path in ("..", "docs", ".", "/", "C:") if WINDOWS else ("..", "docs", "."):  # From the folder in which KazProof was started, which nobody sees.
            self.assertIn("no whole path", self.job("folders.permit", state="failed", project=told["id"], folders=[{"source": "documents", "path": path}])["error"])
        self.assertEqual(self.home.permissions(Path(told["path"])).read_bytes(), allowed)
        self.home.permissions(Path(told["path"])).write_text("schema = 1\nproject = 'other'\n", encoding="utf-8")
        self.assertEqual(self.ask("projects.state", project=told["id"])["problem"], "permissions")
        self.job("folders.permit", project=told["id"], folders=[{"source": "documents", "path": str(self.base / "moved")}, {"source": "governing", "path": str(self.rules)}])
        self.assertEqual(self.ask("projects.state", project=told["id"])["problem"], "")
        kept = [p for p in (self.home.place / home.PERMISSIONS).iterdir() if ".earlier-" in p.name]
        self.assertEqual([p.read_text(encoding="utf-8") for p in kept], ["schema = 1\nproject = 'other'\n"])  # Somebody wrote it, so it is not lost.
        database = self.mine / "My check/.kazproof/kazproof.sqlite3"
        kept = database.read_bytes()
        database.write_bytes(b"no database")
        self.assertEqual(self.ask("projects.state", project=told["id"])["problem"], "broken")
        database.unlink()
        self.assertEqual([self.ask("projects.state", project=told["id"])[k] for k in ("problem", "made", "begun")], ["", False, False])
        database.write_bytes(kept)
        Path(told["path"]).write_text("schema = 1\n", encoding="utf-8")
        self.assertEqual(self.ask("projects.state", project=told["id"])["problem"], "broken")
        Path(told["path"]).unlink()
        self.assertEqual(self.ask("projects.state", project=told["id"])["problem"], "gone")

    def test_a_project_that_moved(self):
        """The permission belongs to the place of the project. Somewhere else the person has to give it once more."""
        told = self.made()
        self.job("projects.first", project=told["id"])
        (self.mine / "My check").rename(self.mine / "Moved")
        there = self.ask("projects.open", path=str(self.mine / "Moved/project.toml"))
        self.assertEqual([x["problem"] for x in self.ask("projects.state", project=there["id"])["folders"]], ["unnamed", "unnamed"])
        self.job("folders.permit", project=there["id"], folders=[{"source": "documents", "path": str(self.docs)}, {"source": "governing", "path": str(self.rules)}])
        self.job("projects.first", project=there["id"])

    def test_the_letter_of_a_network_drive_stays(self):
        with patch.object(Path, "resolve", lambda self, strict=False: Path("//server/share/x/project.toml")):
            self.assertEqual(home.Home.settled(self.base / "project.toml"), self.base / "project.toml" if WINDOWS else Path("//server/share/x/project.toml"))

    def test_forgetting_deletes_nothing(self):
        told = self.made()
        before = tree(self.mine)
        self.ask("projects.forget", project=told["id"])
        self.assertEqual((tree(self.mine), self.ask("projects.list")["projects"]), (before, []))
        self.assertEqual(self.ask("projects.state", project=self.ask("projects.open", path=told["path"])["id"])["problem"], "")

    def test_the_list_that_could_not_be_read_is_told(self):
        self.assertFalse(self.ask("projects.list")["lost"])
        self.write("home/window.json", "{")
        self.window.home = home.Home(self.home.place)
        self.assertTrue(self.ask("projects.list")["lost"])


class FolderTests(PageCase):
    def names(self, **given: object) -> list[tuple[str, str]]:
        return [(x["name"], x["kind"]) for x in self.ask("folders.list", **given)["entries"]]

    def test_folders_and_nothing_else(self):
        self.write("Company/zoo.TOML", "x")
        self.write("Company/secret.zip", "x")
        self.write("Company/.git/config", "x")
        self.write("Company/check/project.toml", "x")
        company = str(self.base / "Company")
        found = self.ask("folders.list")
        self.assertEqual((found["path"], [x["kind"] for x in found["places"]]), (str(self.mine), ["home", "documents", "drive"]))
        self.assertEqual(self.names(path=company), [("check", "folder"), ("Help", "folder"), ("Policy", "folder")])
        self.assertEqual(self.names(path=company, show="projects"), [("check", "folder"), ("Help", "folder"), ("Policy", "folder"), ("zoo.TOML", "file")])
        self.assertEqual(self.names(path=company, show="archives")[-1], ("secret.zip", "file"))
        found = self.ask("folders.list", path=company, show="projects")
        self.assertEqual((found["hidden"], found["up"], [x["name"] for x in found["entries"] if x["project"]]), (1, str(self.base), ["check"]))
        self.assertEqual(self.ask("folders.list", ok=False, show="everything")["code"], 2)

    def test_what_is_in_a_file_is_never_told(self):
        self.write("Company/a.toml", "token = 'very-private'")
        for show in start.ENDINGS:
            self.assertNotIn("very-private", json.dumps(self.ask("folders.list", path=str(self.base / "Company"), show=show)))
        with patch("builtins.open", side_effect=AssertionError("opened")), patch.object(Path, "open", side_effect=AssertionError("opened")):
            context = self.window.context({})
            start._listed(context, {"path": str(self.base / "Company"), "show": "projects"})
            start._look(context, {"path": str(self.base / "Company")})

    def test_a_pasted_file(self):
        file = self.write("Company/a.toml", "x")
        found = self.ask("folders.list", path=str(file), show="projects")
        self.assertEqual((found["chosen"], found["path"]), (str(file), str(file.parent)))
        self.assertEqual(self.ask("folders.list", path=str(file))["problem"], "file")

    def test_what_cannot_be_shown_is_said(self):
        for path, problem in (("docs", "relative"), (str(self.base / "no"), "missing"), (str(self.base / "a\nb"), "written"), (str(self.docs / "returns.md"), "file"), *(((x, "network") for x in NETWORK) if WINDOWS else ())):
            with self.subTest(path):
                self.assertEqual(self.ask("folders.list", path=path)["problem"], problem)
                self.assertEqual(self.ask("folders.look", path=path)["problem"], problem)
        with patch.object(starting.os, "scandir", side_effect=PermissionError(13, "Access is denied")):
            self.assertEqual(self.ask("folders.list", path=str(self.docs))["problem"], "closed")
        self.assertEqual(self.ask("folders.list", path=str(self.docs / ".."))["path"], str(self.base / "Company"))

    def test_a_folder_with_very_many_folders(self):
        for n in range(5):
            (self.mine / f"f{n}").mkdir()
        with patch.object(start, "SHOWN", 3):
            found = self.ask("folders.list")
        self.assertEqual((len(found["entries"]), found["more"]), (3, 2))

    def test_links_are_marked_and_followed_once(self):
        if not link(self.docs, self.mine / "linked"):
            self.skipTest("no links here")
        found = self.ask("folders.list")
        self.assertEqual([(x["name"], x["link"]) for x in found["entries"]], [("linked", True)])
        self.assertEqual(self.ask("folders.list", path=str(self.mine / "linked"))["path"], str(self.docs))
        found = self.ask("folders.look", path=str(self.mine / "linked"))
        self.assertEqual((found["path"], found["link"], found["documents"]), (str(self.docs), True, 1))
        self.assertEqual(self.ask("folders.look", path=str(self.mine))["documents"], 0)

    def test_what_a_folder_holds(self):
        for name in ("a.docx", "deep/b.PDF", "c.rtf", "photo.png", ".git/d.md", "node_modules/e.md"):
            self.write(f"Company/Help/{name}", "x")
        found = self.ask("folders.look", path=str(self.docs))
        self.assertEqual({k: found[k] for k in ("documents", "foreign", "other", "more")}, {"documents": 3, "foreign": 1, "other": 1, "more": False})
        self.assertTrue(starting.counted(self.docs, most=2)["more"])

    def test_folders_and_files_that_somebody_has_to_know_about(self):
        """Names only make the program ask. An old Word file counts with those that nobody can read, before the check refuses it."""
        for name in ("Old versions/a.md", "Old versions/deep/b.md", "x/archive-2019/c.docx", "مسودات/d.md", "الأرشيف/e.md", "نسخ قديمة/f.pdf", "Archive policy/g.md", "ReturnsDrafts/h.md", "not-in-force/m.md", "سياسات غير سارية/n.md",
                     "retired/o.md", "Work in progress/p.md", "no longer valid/q.md", "سياسات منسوخة/r.md", "قيد المراجعة/s.md", "لم تعد سارية/t.md", "لوائح غير نهائية/u.md", "gold/i.md", "progress/v.md", "final/w.md", "المراجعة/x.md", "valid/y.md", "folder/j.md", "scaffold/k.md", "القاعدة/l.md", "archive.md", "Drafts/photo.png", "terms.doc", "x/list.xls", "note.rtf"):
            self.write(f"Company/Help/{name}", "x")
        found = self.ask("folders.look", path=str(self.docs))
        self.assertEqual({x["path"]: x["documents"] for x in found["old"]}, {"Old versions": 2, "x/archive-2019": 1, "مسودات": 1, "الأرشيف": 1, "نسخ قديمة": 1, "Archive policy": 1, "ReturnsDrafts": 1, "not-in-force": 1, "سياسات غير سارية": 1,
                                                                           "retired": 1, "Work in progress": 1, "no longer valid": 1, "سياسات منسوخة": 1, "قيد المراجعة": 1, "لم تعد سارية": 1, "لوائح غير نهائية": 1})
        self.assertEqual((found["foreign"], found["unreadable"], found["documents"]), (3, ["note.rtf", "terms.doc", "x/list.xls"], 27))
        for name in ("Archive policy/a.md", "Drafts/b.md"):
            self.write(f"Company/Two/{name}", "x")
        found = starting.counted(self.docs.parent / "Two", most=1)["old"]  # Which of the two comes first is up to the system.
        self.assertEqual(([x["path"] for x in found], sorted(x["documents"] for x in found)), (["Archive policy", "Drafts"], [0, 1]), "a folder that nobody had time to look into is asked about too")

    def test_which_languages_the_names_tell(self):
        """The same names that a new project reads by. A folder that only looks like one, or holds no document, tells nothing."""
        self.assertEqual(self.ask("folders.look", path=str(self.docs))["languages"], [])
        for name in ("arrivals/a.md", "ar.md", "en/photo.png", ".git/ar/x.md"):
            self.write(f"Company/Help/{name}", "x")
        self.assertEqual(self.ask("folders.look", path=str(self.docs))["languages"], [])
        self.write("Company/Policy/terms.ar.docx", "x")
        self.write("Company/Help/deep/ar/more/b.md", "x")
        self.assertEqual([self.ask("folders.look", path=str(x))["languages"] for x in (self.docs, self.rules)], [["ar"], ["ar"]])

    def test_the_real_places_of_this_computer(self):
        """Only that they are folders. Their names stay here."""
        patch.stopall()
        for path in (*start._usual().values(), *start._drives()):
            self.assertTrue(path.is_absolute())


class ResultsTests(PageCase):
    """The results hold the text of the documents, so their place is never proposed where a service copies it to the internet."""

    def setUp(self):
        super().setUp()
        self.cloud = self.base / "Copied"
        stand = patch.dict(os.environ, {"OneDrive": str(self.cloud)})
        stand.start()
        self.addCleanup(stand.stop)

    def proposed(self, *folders: Path) -> Path:
        return Path(self.ask("folders.results", folders=[str(x) for x in folders])["place"])

    def cloudy(self, path: object) -> str:
        return self.ask("folders.results", place=str(path))["cloud"]

    def test_the_usual_place_is_no_copied_one(self):
        """Windows moves the folder for documents into OneDrive when somebody agrees once. That one is not proposed, and nothing in it."""
        with patch.object(start, "_usual", lambda: {"home": self.mine, "documents": self.cloud / "Documents"}):
            (self.cloud / "Documents").mkdir(parents=True)
            self.assertEqual(self.proposed(self.docs), self.mine / "KazProof")
            self.assertEqual(self.proposed(self.cloud / "Documents"), self.mine / "KazProof")
        with patch.object(start, "_usual", lambda: {"home": self.cloud}):  # The whole folder of this person is copied. The drive of the documents still has a place.
            self.assertEqual(self.proposed(self.docs), clouds._root(self.docs) / "KazProof" if clouds._root(self.docs) else Path())

    def test_a_place_on_the_drive_of_the_documents(self):
        far = self.base / "far"
        with patch.object(clouds, "_together", lambda one, other: one != self.docs), patch.object(clouds, "_root", lambda path: far):
            self.assertEqual(self.proposed(self.docs, self.rules), far / "KazProof")
        with patch.object(clouds, "_together", lambda one, other: False), patch.object(clouds, "_root", lambda path: None):  # A drive that can be taken out, or one that nobody may write on.
            self.assertEqual(self.proposed(self.docs), self.mine / "KazProof")

    def test_never_among_the_documents(self):
        with patch.object(clouds, "_root", lambda path: None):
            self.assertEqual(self.ask("folders.results", folders=[str(self.mine)])["place"], "")
        with patch.object(clouds, "_root", lambda path: self.base / "far"):
            self.assertEqual(self.proposed(self.mine), self.base / "far/KazProof")

    def test_the_last_choice_counts(self):
        chosen = self.base / "Checks"
        self.made(place=str(chosen))
        self.assertEqual(self.proposed(self.docs), chosen)
        self.assertEqual(home.Home(self.home.place).results, str(chosen))  # Also in the next window.
        self.assertEqual(self.proposed(chosen), self.mine / "KazProof")
        self.made(place=str(self.cloud))  # Somebody can want it. It is still not proposed.
        self.assertEqual(self.proposed(self.docs), self.mine / "KazProof")
        self.made(place=str(chosen), name="Another")
        shutil.rmtree(chosen)
        self.assertEqual(self.proposed(self.docs), self.mine / "KazProof")

    def test_which_service_copies_a_folder(self):
        for path, service in ((self.cloud, "OneDrive"), (self.cloud / "a/b", "OneDrive"), (f"{self.cloud}-not", ""), (self.mine, ""), (self.base / "OneDrive - Company/x", "OneDrive"), (self.base / "Dropbox (Personal)", "Dropbox"), (self.base / "dropbox", "Dropbox"),
                              (self.base / "My Drive/x", "Google Drive"), (self.base / "Library/CloudStorage/GoogleDrive-kim@example.org/x", "Google Drive"), (self.base / "iCloudDrive", "iCloud"), (self.base / "Mobile Documents/x", "iCloud"), (self.base / "Dropboxes", ""), ("here", ""), ("", "")):
            with self.subTest(path):
                self.assertEqual(self.cloudy(path), service)
        self.write("Kim/.dropbox/info.json", json.dumps({"personal": {"path": str(self.base / "Box of Kim")}, "other": 1}))
        self.assertEqual((self.cloudy(self.base / "Box of Kim/x"), self.cloudy(self.mine)), ("Dropbox", ""))
        self.write("Kim/.dropbox/info.json", "[")
        self.assertEqual(self.cloudy(self.base / "Box of Kim/x"), "")

    def test_a_link_into_a_copied_folder(self):
        self.cloud.mkdir()
        if not link(self.cloud, self.base / "Harmless"):
            self.skipTest("no links here")
        self.assertEqual(self.cloudy(self.base / "Harmless/new"), "OneDrive")

    def test_what_windows_knows_about_other_services(self):
        with patch.object(clouds, "_windows", lambda: iter([(str(self.base / "Company cloud"), "Nextcloud"), ("", "x")])):
            self.assertEqual(clouds.service(self.base / "Company cloud/x", clouds.known(self.mine, {}, "win32")), "Nextcloud")
        if WINDOWS:
            for path, name in clouds._windows():  # Their names stay here.
                self.assertTrue(path and name)

    def test_a_chosen_place_that_is_not_there_yet(self):
        """The proposed folder is made with the check. Whoever wants another one begins in the nearest folder that is there."""
        self.assertEqual(self.ask("folders.list", path=str(self.mine / "KazProof/deep"))["problem"], "missing")
        self.assertEqual(self.ask("folders.list", path=str(self.mine / "KazProof/deep"), near=True)["path"], str(self.mine))


class EarlierTests(PageCase):
    def setUp(self):
        super().setUp()
        self.folder = archive.write_folder(self.base / "audit", archive.build())
        self.project = self.made()["id"]

    def test_a_trial_and_then_for_real(self):
        config = Path(self.ask("projects.list")["projects"][0]["path"])
        tried = self.job("import.try", project=self.project, archive=str(self.folder), documents="documents")["outcome"]["result"]
        self.assertEqual((tried["activated"], tried["unique"]), (False, {"claims": 6, "findings": 4, "withdrawn": 1, "documents": 3, "groups": 2}))
        self.assertEqual(self.result("workspace", "check", config)["records"], {})
        self.assertEqual(tried, self.result("import", config, self.folder, "--map", "documents=documents", "--dry-run"))
        done = self.job("import.run", project=self.project, archive=str(self.folder), documents="documents")["outcome"]["result"]
        self.assertEqual((done["activated"], done["unique"]), (True, tried["unique"]))
        self.assertTrue(self.result("import", config, self.folder, "--map", "documents=documents")["already_imported"])

    def test_what_is_refused(self):
        self.write("nothing/a.txt", "x")
        for more, said in (({"archive": str(self.base / "nothing")}, "found no earlier audit here"), ({"archive": "audit"}, "whole path"), ({"archive": str(self.folder), "documents": "--json"}, "unknown source"), ({"archive": str(self.folder), "documents": "a=b"}, "unknown source"),
                           *(((({"archive": x}, "drive of this computer")) for x in NETWORK) if WINDOWS else ())):
            for action in ("import.try", "import.run"):
                self.assertIn(said, self.job(action, state="failed", project=self.project, **more)["error"])


TEXTS = {k: json.loads((server.WEB / f"texts/start.{k}.json").read_text(encoding="utf-8")) for k in ("en", "ar")}
JUDGE = {k: json.loads((server.WEB / f"texts/judge.{k}.json").read_text(encoding="utf-8")) for k in ("en", "ar")}
OVERVIEW = {k: json.loads((server.WEB / f"texts/results.{k}.json").read_text(encoding="utf-8")) for k in ("en", "ar")}
OVER = """[...document.querySelectorAll('body *')].filter((e) => { const r = e.getBoundingClientRect(); return r.width > 1 && !e.closest('ul, .skip, #skip') && (r.left < -1 || r.right > innerWidth + 1); }).map((e) => `${e.tagName} ${e.className} ${e.innerText}`)"""


class TextTests(unittest.TestCase):
    def test_everything_that_can_happen_has_words(self):
        """These names are put together while the page runs, so no search finds them."""
        kinds = {*(f"why.{x}" for x in (*starting.OBSTACLES, "none", "broken", "unnamed")), *(f"state.{x}" for x in ("gone", "broken", "permissions", "folders")),
                 *(f"pick.{x}" for x in (*start.ENDINGS, "home", "desktop", "documents", "downloads")), *(f"import.{x}" for x in ("claims", "findings", "withdrawn", "pages", "groups")),
                 *(x + more for x in ("documents", "decides", "languages", "pairs", "place", "summary") for more in ("", ".title")), "done.failed", "done.stopped", "pairs.yes", "pairs.no", *(f"summary.pairs.{x}" for x in ("yes", "no", "none"))}
        for language, texts in TEXTS.items():
            self.assertEqual({x for x in kinds if f"start.{x}" not in texts}, set(), language)


@unittest.skipUnless(CHROME, "no Chromium browser")
class BrowserTests(PageCase):
    def setUp(self):
        super().setUp()
        self.page = Browser(width=1100)
        self.addCleanup(self.page.__exit__)
        self.language = "en"

    def text(self, name: str, **values: object) -> str:
        return TEXTS[self.language][f"start.{name}"].format(**values)

    def open(self, path: str = "/", **settings: str) -> None:
        self.ask("person.set", **{"person": "Rana", **settings})
        self.language = settings.get("language", self.language)
        self.page.open("about:blank")  # Another address of the same page would not load it anew.
        self.page.open(self.address(path))
        self.page.wait("document.body.dataset.ready")

    def at(self, path: str) -> None:
        self.page.wait(f"location.hash === {json.dumps('#' + path)} && !!document.querySelector('#page h1')")

    def press(self, name: str, where: str = "#page button") -> None:
        self.page.click(where, self.text(name))

    def judge_is_next(self) -> None:
        """Rules found something, and an AI can say what it is worth."""
        self.page.wait("document.querySelector('#page .foot .primary')?.innerText === " + json.dumps(JUDGE[self.page.js("document.documentElement.lang")]["judge.next.go"]))

    def says(self, name: str, where: str = "#page", **values: object) -> None:
        self.page.wait(f"document.querySelector({json.dumps(where)})?.innerText.includes({json.dumps(self.text(name, **values))})")

    def value(self, where: str) -> str:
        return self.page.js(f"document.querySelector({json.dumps(where)}).value")

    def choose(self, path: object) -> None:
        """Paste a path into the dialog and take it."""
        self.page.wait("!!document.querySelector('dialog.picker ul button, dialog.picker [role=status] *')")
        self.page.fill("dialog.picker input", str(path))
        self.press("pick.take", "dialog.picker button")
        self.page.wait("!document.querySelector('dialog.picker')")

    def fine(self) -> None:
        self.assertEqual(self.page.errors, [])
        self.assertEqual(self.page.js(OVER), [])

    def begin(self) -> None:
        """A new check with both folders, up to the question what decides."""
        self.press("new.go")
        self.at("/new")
        for n, path in enumerate((self.docs, self.rules), 1):
            self.press("documents.add")
            self.choose(path)
            self.page.wait(f"document.querySelectorAll('#page .card').length === {n}")
        self.press("next")
        self.at("/new/decides")

    def test_a_new_check_from_the_first_page_to_its_result(self):
        before = tree(self.base / "Company")
        self.open(person="")
        self.page.fill("#page .card input", "Rana")
        self.press("person.save")
        self.page.wait("!document.querySelector('#page input')")
        self.assertEqual(home.Home(self.home.place).person, "Rana")
        self.begin()
        self.page.js("document.querySelectorAll('.choice input')[1].click()")
        self.press("next")
        self.at("/new/languages")
        self.press("next")
        self.at("/new/place")
        self.assertEqual(self.value(".path input"), str(self.mine / "KazProof"))
        self.page.fill(".path input", str(self.base / "OneDrive"))
        self.says("place.cloud", service="OneDrive")
        self.page.fill(".path input", str(self.mine))
        self.press("next")
        self.at("/new/summary")
        shown = self.page.text("#page")
        for path in (self.docs, self.rules, self.mine / "My check", self.home.place / "permissions"):
            self.assertIn(str(path), shown)
        self.assertEqual((list(self.mine.iterdir()), (self.home.place / home.PERMISSIONS).exists()), ([], False))  # Until now it only asked.
        self.press("summary.go")
        self.at("/new/done")
        self.judge_is_next()
        self.assertEqual(self.page.js("[...document.querySelectorAll('.numbers dd')].map((x) => x.innerText)"), ["2", "1", "0"])
        config = self.mine / "My check/project.toml"
        self.assertEqual({x.id: x.role for x in load_project(config).sources}, {"documents": "publication", "governing": "obligation"})
        self.assertEqual({x.source: x.path for x in load_permissions(self.home.permissions(config), "my-check", config.parent).folders}, {"documents": self.docs, "governing": self.rules})
        with Store.open(load_project(config).state, readonly=True) as store:
            self.assertEqual({x.actor for x in store.events()}, {"Rana"})
        self.assertEqual(tree(self.base / "Company"), before)
        self.fine()
        self.press("done.review")
        self.page.wait(f"location.hash === '#/project/{self.home.projects()[0]['id']}/review'")

    def test_other_documents_bring_another_place_until_somebody_chooses_one(self):
        """The proposal goes with the drive of the documents. What the person typed stays, also after a way back."""
        self.open()
        self.begin()

        def place(proposed: str) -> str:
            with patch.object(clouds, "proposed", lambda *given: self.base / proposed):
                self.page.js("location.hash = '/new/languages'")
                self.at("/new/languages")
                self.press("next")
                self.at("/new/place")
                return Path(self.value(".path input")).name
        self.assertEqual([place(x) for x in ("one", "two")], ["one", "two"])
        self.page.fill(".path input", str(self.mine))
        self.assertEqual(place("three"), self.mine.name)

    def test_a_drive_keeps_its_letter_first(self):
        """Between Arabic words `C:` would turn into `:C`."""
        self.open("/new", language="ar")
        self.press("documents.add")
        self.page.wait("!!document.querySelector('dialog.picker bdi[dir=ltr]')")
        self.assertRegex(self.page.js("document.querySelector('dialog.picker bdi[dir=ltr]').textContent"), "^([A-Z]:|/)")
    def test_pages_in_a_language_that_nobody_ticked(self):
        """A name such as `ar` tells the language, and the step says so. Without such a name the result says what to do, and not that the files are damaged."""
        arabic = "# الإرجاع\n\nيمكنك إرجاع المنتج خلال 20 يومًا بعد التسليم. نرد المبلغ خلال أسبوع واحد إلى وسيلة الدفع نفسها.\n"
        self.write("Company/Help/ar/returns.md", arabic)
        self.open()
        self.begin()
        self.page.js("document.querySelectorAll('.choice input')[1].click()")
        self.press("next")
        self.at("/new/languages")
        self.assertEqual(self.page.js("[...document.querySelectorAll('.choice input:checked')].map((x) => x.value)"), ["en", "ar", "en"])
        self.says("languages.seen", languages="Arabic")
        self.page.js("document.querySelector('.choice input[value=ar]').click()")
        self.press("next")
        self.at("/new/place")
        self.page.fill(".path input", str(self.mine))
        self.press("next")
        self.at("/new/summary")
        self.press("summary.go")
        self.at("/new/done")
        self.says("done.language")
        self.assertIn(OVERVIEW["en"]["results.why.language"], self.page.text("#page"))
        self.assertNotIn(self.text("done.fix"), self.page.text("#page"))
        self.assertNotIn("locales", self.page.text("#page"))
        self.press("done.languages", "#page .foot .primary")
        self.page.wait("location.hash.endsWith('/settings/languages') && document.querySelector('#page').innerText.includes('returns.md')")
        self.page.click("#page button", "Read in Arabic")
        self.page.wait("document.querySelector('#page .tag')?.innerText === 'The next check reads it in Arabic'")
        self.assertIn("read again", self.page.text("#page .done"))
        self.page.click("#page .done button.primary", "Check now")
        self.page.wait("location.hash.endsWith('/settings/languages') === false && document.querySelector('.results-standing')?.innerText.includes('checked') || !!document.querySelector('.results-standing') && !document.querySelector('#page[aria-busy=true]') && !document.body.innerText.includes('Set the languages')")
        self.assertEqual(self.page.errors, [])

    def test_next_waits_for_a_folder_that_is_still_looked_at(self):
        """A large folder takes a while. A click on Next in that time must not judge the list without it."""
        self.open("/new")
        self.press("documents.add")
        self.choose(self.docs)
        self.says("holds", count=1)
        self.page.js("import('/app.js').then(({ app }) => { const ask = app.ask; app.ask = async (name, given) => { if (name === 'folders.look') await new Promise((r) => setTimeout(r, 700)); return ask(name, given); }; })")
        self.press("documents.add")
        self.choose(self.docs.parent)
        self.press("next")
        self.says("why.overlap")
        self.at("/new")

    def test_each_step_says_what_is_missing(self):
        self.open("/new")
        self.press("next")
        self.says("documents.missing")
        self.press("documents.add")
        self.choose(self.docs)
        self.says("holds", count=1)
        self.press("documents.add")
        self.choose(self.docs)
        self.says("why.twice")
        self.press("documents.add")
        self.choose(self.docs.parent)
        self.press("next")
        self.says("why.overlap")
        self.page.js("[...document.querySelectorAll('#page .card button')].at(-1).click()")
        self.press("next")
        self.at("/new/decides")
        self.says("decides.one")
        self.page.js("document.querySelector('.choice input').click()")
        self.press("next")
        self.says("decides.all")
        self.page.js("document.querySelector('.choice input').click()")
        self.press("next")
        self.at("/new/languages")
        self.page.js("document.querySelector('.choice input[value=en]').click()")  # It is chosen at first.
        self.press("next")
        self.says("languages.missing")
        self.page.js("document.querySelector('.choice input[value=ar]').click()")
        self.press("next")
        self.at("/new/place")
        self.page.fill(".path input", str(self.docs))
        self.press("next")
        self.says("why.around")
        self.page.fill(".path input", "//server/share")
        self.press("next")
        self.says("why.network" if WINDOWS else "why.missing")
        self.assertEqual(tree(self.mine), {})
        self.fine()

    def test_a_folder_and_its_button_stand_side_by_side_in_both_directions(self):
        measure = "(() => { const [label, field, button] = ['.path input', '.path button'].reduce((all, x) => [...all, document.querySelector(x).getBoundingClientRect()], [document.querySelector('label').getBoundingClientRect()]); return document.dir === 'rtl' ? [label.right - field.right, field.left - button.right] : [field.left - label.left, button.left - field.right]; })()"
        for language in ("en", "ar"):
            self.open("/open", language=language)
            self.assertEqual(self.page.js("document.dir"), "rtl" if language == "ar" else "ltr")
            self.assertEqual([round(x) for x in self.page.js(measure)], [0, 8], language)

    def test_what_was_chosen_stays_while_somebody_goes_back(self):
        self.open()
        self.begin()
        self.page.js("document.querySelectorAll('.choice input')[1].click()")
        self.press("back")
        self.at("/new")
        self.assertEqual(self.page.js("document.querySelectorAll('#page .card').length"), 2)
        self.press("next")
        self.at("/new/decides")
        self.assertEqual(self.page.js("[...document.querySelectorAll('.choice input')].map((x) => x.checked)"), [False, True])
        self.page.js("location.reload()")
        self.at("/new")  # A page that was loaded anew knows nothing, so it begins at the first step.

    def test_the_dialog_with_the_keyboard(self):
        self.open("/open")
        self.page.js("document.querySelector('.path button').focus()")
        self.page.press("Enter")
        self.page.wait("document.querySelectorAll('dialog.picker li button').length === 1 || !!document.querySelector('dialog.picker [role=status] *')")
        self.assertEqual(self.page.js("document.querySelector('dialog.picker').contains(document.activeElement)"), True)
        self.page.press("Escape")
        self.page.wait("!document.querySelector('dialog')")
        self.assertEqual((self.value(".path input"), self.page.js("document.activeElement === document.querySelector('.path input')")), ("", True))
        self.page.js("location.hash = '#/new'")
        self.at("/new")
        self.page.js("[...document.querySelectorAll('#page button')].find((x) => !x.disabled).focus()")
        self.page.press("Enter")
        self.page.wait("!!document.querySelector('dialog.picker input')")
        self.page.js("document.querySelector('dialog.picker input').focus()")
        self.page.fill("dialog.picker input", f'"{self.base / "Company"}"')  # as Windows copies a path
        self.page.press("Enter")
        self.page.wait("document.querySelectorAll('dialog.picker li button').length === 2")
        self.page.js("document.querySelector('dialog.picker li button').focus()")
        self.page.press("ArrowDown")
        self.assertEqual(self.page.js("document.activeElement.querySelector('bdi').innerText"), "Policy")
        self.page.press("Enter")
        self.page.wait(f"document.querySelector('dialog.picker input').value === {json.dumps(str(self.rules))}")
        self.says("pick.empty", "dialog.picker")
        self.press("pick.up", "dialog.picker button")
        self.page.wait("document.querySelectorAll('dialog.picker li button').length === 2")
        self.page.press("Escape")
        self.page.wait("!document.querySelector('dialog')")
        self.page.wait("document.activeElement?.matches('#page button')")
        self.assertEqual(self.page.js("document.querySelectorAll('#page .card').length"), 0)
        self.fine()

    def test_a_path_that_is_pasted_before_the_list_is_there(self):
        self.open("/new")
        listed = start._listed
        def slow(context: Context, given: dict[str, object]) -> object:
            time.sleep(0.6)
            return listed(context, given)
        self.window.actions = {**self.window.actions, "folders.list": replace(self.window.actions["folders.list"], call=slow)}
        self.press("documents.add")
        self.page.fill("dialog.picker input", str(self.rules))
        self.says("pick.empty", "dialog.picker")
        self.assertEqual(self.value("dialog.picker input"), str(self.rules))
        self.press("pick.take", "dialog.picker button")
        self.page.wait("document.querySelectorAll('#page .card').length === 1")
        self.assertIn(str(self.rules), self.page.text("#page .card"))
        self.fine()

    def two(self, language: str = "en") -> None:
        self.write("Company/Help/ar/returns.md", "# الإرجاع\n\nيمكنك إرجاع المنتج خلال 9 أيام.\n")
        self.open("/", language=language)
        self.begin()
        self.page.js("document.querySelectorAll('.choice input')[1].click()")
        self.press("next")
        self.at("/new/languages")
        self.page.js("[...document.querySelectorAll('.choice input[type=checkbox]:not(:checked)')].forEach((x) => x.click())")
        self.press("next")
        self.at("/new/pairs")

    def test_documents_in_two_languages_are_shown_and_a_person_answers(self):
        for language in ("en", "ar"):
            self.two(language)
            for path in ("Help/returns.md", "Help/ar/returns.md"):
                self.assertIn(path, self.page.text("#page table"))
            self.press("next")
            self.says("pairs.missing")
            self.page.js("document.querySelector('input[value=yes]').click()")
            self.press("next")
            self.at("/new/place")
            self.page.fill(".path input", str(self.mine))
            self.page.fill("#page .field input", f"check {language}")
            self.press("next")
            self.at("/new/summary")
            self.says("summary.pairs.yes")
            self.press("summary.go")
            self.at("/new/done")
            spec, = load_project(self.mine / f"check {language}/project.toml").translations
            self.assertEqual(spec.original, "en")
            self.fine()

    def test_the_main_language_with_which_most_documents_find_their_counterpart(self):
        """An Arabic window begins with Arabic. The documents without a sign are in English here, so the step proposes English and says why, and another choice is told what it costs."""
        for n in range(2):
            for path, text in ((f"a{n}.md", "# Orders\n"), (f"ar/a{n}.md", "# الطلبات\n"), (f"tips/en/{n}.md", "# Tips\n"), (f"tips/ar/{n}.md", "# نصائح\n")):
                self.write(f"Company/Help/{path}", text)
        for language, (en, ar) in (("ar", ("الإنجليزية", "العربية")), ("en", ("English", "Arabic"))):
            self.open("/", language=language)
            self.begin()
            self.page.js("document.querySelectorAll('.choice input')[1].click()")
            self.press("next")
            self.at("/new/languages")
            main = "document.querySelector('input[name=main]:checked')?.value"
            self.page.wait(f"{main} === 'en'")
            most, least = 4, 2
            self.says("languages.most", language=en, count=most)
            self.page.js("document.querySelector('input[name=main][value=ar]').click()")
            told = {"first": en, "more": most, "main": ar, "count": least}
            self.says("languages.better", **told)
            self.press("next")
            self.at("/new/pairs")
            self.says("languages.better", **told)  # Some documents belong together with this one too, and that must not hide the others.
            self.press("back")
            self.at("/new/languages")
            self.assertEqual(self.page.js(main), "ar", "what a person chose stays")
            self.press("next")
            self.at("/new/pairs")
            self.page.click("#page button", self.text("pairs.first.do", first=en))
            self.page.wait(f"!document.querySelector('#page').innerText.includes({json.dumps(self.text('languages.better', **told))}) && document.querySelector('#page table')?.innerText.includes('Help/a0.md')")
            self.press("back")
            self.at("/new/languages")
            self.assertEqual(self.page.js(main), "en")
            self.fine()

    def test_every_page_calls_a_source_by_its_folder(self):
        there = self.made()["id"]
        for language in ("en", "ar"):
            self.open(f"/project/{there}", language=language)
            self.job("projects.first", project=there) if language == "en" else None
            for rest in ("", "/documents", "/documents/statements", "/review", "/review/evidence/evidence", "/settings/sources", "/settings/rules", "/settings/permissions", "/reports"):
                turn = self.page.js("document.body.dataset.ready")
                self.page.js(f"location.hash = '#/project/{there}{rest}/'") if rest else None
                self.page.wait(f"document.body.dataset.ready !== {json.dumps(turn)} || {json.dumps(not rest)}")
                text = self.page.text("#page")
                self.assertNotRegex(text, r"\b(documents|governing)\b(?=[/ (:]|$)" if language == "ar" else r"\b(documents|governing)/|\bgoverning\b", rest)
                if rest in ("/documents", "/documents/statements"):
                    self.assertIn("Policy/terms.md" if rest == "/documents" else "Help/returns.md", text)
            self.fine()

    def test_folders_with_old_documents_need_an_answer(self):
        """Nothing is left out in silence, and nothing is read in silence."""
        self.write("Company/Policy/archive/terms-2019.md", RULES)
        self.write("Company/Help/مسودات/new.md", PAGE)
        for language in ("en", "ar"):
            self.open("/", language=language)
            self.begin()
            self.page.js("document.querySelectorAll('.choice input[type=checkbox]')[1].click()")
            self.says("old.text")
            self.assertEqual(self.page.js("[...document.querySelectorAll('[data-old]')].map(x => x.dataset.old)"), ["مسودات", "archive"])
            self.assertEqual(self.page.js("document.querySelectorAll('#page input[type=radio]:checked').length"), 0)
            self.press("next")
            self.says("old.missing")
            self.page.js("document.querySelector('[data-old=archive] input[value=out]').click()")
            self.press("next")
            self.says("old.missing")
            self.page.js("document.querySelector('[data-old=مسودات] input[value=in]').click()")
            self.press("next")
            self.at("/new/languages")
            self.press("next")
            self.at("/new/place")
            self.page.fill(".path input", str(self.mine))
            self.page.fill("#page .field input", f"check {language}")
            self.press("next")
            self.at("/new/summary")
            for name in ("summary.old.out", "summary.old.in"):
                self.says(name)
            self.press("summary.go")
            self.at("/new/done")
            self.assertEqual({x.id: x.exclude for x in load_project(self.mine / f"check {language}/project.toml").sources}, {"documents": (), "governing": ("archive/**",)})
            self.fine()

    def test_an_answer_counts_only_for_what_was_shown(self):
        self.two()
        self.page.js("document.querySelector('input[value=no]').click()")
        self.press("next")
        self.at("/new/place")
        self.press("back")
        self.at("/new/pairs")
        self.assertTrue(self.page.js("document.querySelector('input[value=no]').checked"))
        self.press("back")
        self.at("/new/languages")
        self.page.js("[...document.querySelectorAll('input[type=radio]')].find((x) => !x.checked).click()")
        self.press("next")
        self.at("/new/pairs")
        self.assertEqual(self.page.js("document.querySelectorAll('input[type=radio]:checked').length"), 0)

    def test_names_that_tell_nothing_are_said_and_no_dead_end(self):
        self.write("Company/Help/ar/another.md", "# الإرجاع\n")
        (self.docs / "ar/returns.md").unlink(missing_ok=True)
        self.open("/")
        self.begin()
        self.press("next")
        self.at("/new/languages")
        self.press("next")
        self.at("/new/pairs")
        self.says("pairs.none")
        self.press("next")
        self.at("/new/place")

    def test_a_folder_called_arabic(self):
        self.write("Company/Arabic/returns.md", "# الإرجاع\n\nيمكنك إرجاع المنتج خلال 9 أيام.\n")
        self.rules = self.base / "Company/Arabic"
        self.open("/")
        self.begin()
        self.press("next")
        self.at("/new/languages")
        self.assertEqual(self.page.js("[...document.querySelectorAll('#page select')].slice(-2).map((x) => x.value)"), ["", "ar"])
        self.press("next")
        self.at("/new/pairs")
        for path in ("Help/returns.md", "Arabic/returns.md"):
            self.assertIn(path, self.page.text("#page table"))
        self.fine()

    def test_a_new_check_begins_with_the_language_of_the_window(self):
        """Documents that are read in the wrong language give no statement, and whoever reads Arabic here mostly has Arabic documents."""
        for language in ("ar", "en"):
            self.open("/", language=language)
            self.begin()
            self.page.js("document.querySelector('.choice input').click()")
            self.press("next")
            self.at("/new/languages")
            self.assertEqual(self.page.js("[...document.querySelectorAll('.choice input:checked')].map(x => x.value)"), [language])

    def test_the_next_folder_is_looked_for_beside_the_last_one(self):
        self.open("/new")
        self.press("documents.add")
        self.choose(self.docs)
        self.says("holds", count=1)
        self.press("documents.add")
        self.page.wait("!!document.querySelector('dialog.picker ul button')")
        self.assertEqual(Path(self.value("dialog.picker input")), self.docs.parent)
        self.assertIn(self.docs.name, self.page.text("dialog.picker ul"))

    def test_a_folder_that_cannot_be_shown(self):
        self.write("Company/a.txt", "secret words")
        self.open("/new")
        self.press("documents.add")
        self.says("pick.empty", "dialog.picker")
        for path, kind in ((self.base / "no", "missing"), (self.base / "Company/a.txt", "file"), ("Company", "relative"), *(((NETWORK[0], "network"),) if WINDOWS else ())):
            self.page.fill("dialog.picker input", str(path))
            self.press("pick.take", "dialog.picker button")
            self.says(f"why.{kind}", "dialog.picker")
        with patch.object(os, "scandir", side_effect=PermissionError(13, "no")):
            self.page.fill("dialog.picker input", str(self.docs))
            self.press("pick.go", "dialog.picker button")
            self.says("why.closed", "dialog.picker")
        self.assertNotIn("secret", self.page.text("dialog.picker"))
        self.fine()

    def test_names_that_try_to_be_something_else(self):
        names = ["--help", "It's & old", "a\u202egpj.exe", *(() if WINDOWS else ("<img src=x onerror=alert(1)>", "two\nlines"))]
        for n in (*names, "..x"):
            self.write(f"odd/{n}/a.md", PAGE)
        self.open("/new")
        self.press("documents.add")
        self.page.wait("!!document.querySelector('dialog.picker input')")
        self.page.fill("dialog.picker input", str(self.base / "odd"))
        self.press("pick.go", "dialog.picker button")
        self.page.wait(f"document.querySelectorAll('dialog.picker li').length === {len(names)}")
        shown = self.page.js("[...document.querySelectorAll('dialog.picker li bdi')].map((x) => x.textContent)")
        self.assertEqual(sorted(shown), sorted(n.replace("\u202e", "\ufffd").replace("\n", "\ufffd") for n in names))
        self.says("pick.hidden", "dialog.picker", count=1)
        self.assertEqual(self.page.js("document.querySelectorAll('dialog.picker img').length"), 0)
        self.page.press("Escape")
        for path in (self.base / "odd/--help", self.base / "odd/a\u202egpj.exe"):
            self.press("documents.add")
            self.choose(path)
        self.page.wait("document.querySelectorAll('#page .card').length === 2")
        self.assertNotIn("\u202e", self.page.text("#page"))
        self.press("next")
        self.at("/new/decides")
        self.fine()

    def test_a_project_that_exists_and_its_folders(self):
        path = Path(self.made()["path"])
        self.ask("projects.forget", project=self.home.projects()[0]["id"])
        self.docs.rename(self.base / "moved")
        self.open("/open")
        self.press("open.go")
        self.says("open.missing")
        self.page.fill(".path input", str(self.mine))
        self.press("open.go")
        self.says("why.none")
        self.assertEqual(self.home.projects(), [])
        self.page.fill(".path input", str(path.parent))
        self.press("open.go")
        ident = self.page.wait("location.hash.match(/^#.folders.(.+)$/)?.[1]")
        self.says("why.missing")
        self.says("folders.there")
        self.page.fill(".path input", str(self.base / "moved"))
        self.press("folders.save")
        self.page.wait(f"location.hash === '#/project/{ident}'")
        self.says("folders.saved", "#said")
        self.assertEqual({x.source: x.path for x in load_permissions(self.home.permissions(path), "my-check", path.parent).folders}, {"documents": self.base / "moved", "governing": self.rules})
        self.fine()

    def test_folders_of_a_project_that_needs_no_choice(self):
        """A project whose folders are inside of it asks for none, and one that is lost is only named."""
        place = self.base / "inside"
        (place / "docs").mkdir(parents=True)
        (place / "project.toml").write_text('schema = 1\nproject = "inside"\nas_of = "2027-01-01T00:00:00Z"\nlanguages = ["en"]\n[[sources]]\nid = "docs"\nkind = "files"\nroot = "docs"\nrole = "publication"\n', encoding="utf-8")
        ident = self.home.remember(place / "project.toml")["id"]
        self.open(f"/folders/{ident}")
        self.says("folders.none")
        self.assertNotIn("so you choose them", self.page.text("main"))
        (place / "docs").rmdir()
        self.open("/")
        self.open(f"/folders/{ident}")
        self.says("folders.lost")
        self.assertNotIn("so you choose them", self.page.text("main"))
        self.assertEqual(self.page.js("[...document.querySelectorAll('main button')].map((x) => x.innerText)"), ["Go to the start"])

    def test_the_list_of_projects(self):
        fresh, gone = Path(self.made(name="Fresh")["path"]), Path(self.made(name="Gone")["path"])
        gone.unlink()
        self.open()
        self.says("state.gone")
        self.says("state.fresh")
        self.press("forget")
        self.says("forget.text", "dialog")
        self.page.click("dialog button", self.text("cancel"))
        self.page.wait("!document.querySelector('dialog')")
        self.assertEqual(len(self.home.projects()), 2)
        self.press("forget")
        self.page.click("dialog button.primary")
        self.says("forgotten", "#said")
        self.assertEqual([x["folder"] for x in self.home.projects()], ["Fresh"])
        self.assertTrue(gone.parent.is_dir())
        self.page.wait("document.querySelectorAll('#page .card').length === 1")
        self.press("state.run")
        self.at("/new/done")
        self.assertTrue(self.ask("projects.state", project=self.home.projects()[0]["id"])["begun"])
        self.assertTrue(fresh.is_file())
        self.fine()

    def test_a_first_check_that_did_not_finish(self):
        self.made()
        self.open()
        for problem, name in ((InvalidInput("no <b>room</b>"), "failed"), (Cancelled("stopped"), "stopped")):
            with patch.object(Context, "run", side_effect=problem):
                self.press("state.run" if name == "failed" else "done.again")
                self.says(f"done.{name}")
                self.says("done.kept" if name == "failed" else "done.halted")
            self.assertEqual("no <b>room</b>" in self.page.text("#page"), name == "failed")
        self.press("done.again")
        self.judge_is_next()
        self.fine()

    def test_the_result_says_what_each_number_counts(self):
        self.docs.joinpath("scan.pdf").write_bytes(b"%PDF-1.4\n%broken\n")
        self.docs.joinpath("notes.zzz").write_bytes(b"\x01\x02\x03")
        self.made()
        self.open()
        self.press("state.run")
        self.at("/new/done")
        self.assertEqual(self.page.js("[...document.querySelectorAll('.numbers > div')].map((x) => [x.querySelector('dt').innerText, x.querySelector('dd').innerText])"),
                         [[self.text(f"done.{x}"), n] for x, n in (("statements", "2"), ("points", "1"), ("unread", "2"))])
        listed = self.page.js("[...document.querySelectorAll('#page .card ul > li')].map((x) => x.innerText)")
        self.assertEqual((len(listed), "notes.zzz" in listed[0], "scan.pdf" in listed[1]), (2, True, True))
        self.assertIn(OVERVIEW["en"]["results.state.unknown"], listed[0])
        self.fine()

    def test_documents_in_another_language_lead_to_the_languages(self):
        """Nothing is wrong with the files, and what seems to differ in them is no result."""
        for path in (*self.docs.glob("*.md"), *self.rules.glob("*.md")):
            path.write_text(ARABIC, encoding="utf-8")
        ident = self.made()["id"]
        self.open()
        self.press("state.run")
        self.says("done.language")
        self.assertNotIn(self.text("done.fix"), self.page.text("#page"))
        self.assertEqual(self.page.js("document.querySelectorAll('.foot .primary').length"), 1)
        self.press("done.languages", "#page .foot .primary")
        self.page.wait(f"location.hash === '#/project/{ident}/settings/languages' && document.querySelectorAll('#page .paged li').length > 0")
        self.open(f"/project/{ident}", language="ar")
        self.page.wait("document.querySelector('#page .foot .primary')?.innerText === " + json.dumps(OVERVIEW["ar"]["results.languages"]))
        self.fine()

    def test_an_earlier_audit(self):
        self.write("nothing/a.txt", "x")
        folder = archive.write_folder(self.base / "audit", archive.build())
        config = Path(self.made()["path"])
        self.open("/import")
        self.press("import.look")
        self.says("import.missing")
        self.page.fill(".path input", str(self.base / "nothing"))
        self.press("import.look")
        self.says("import.refused")
        self.page.fill(".path input", str(folder))
        self.press("import.look")
        self.says("import.would")
        self.assertEqual(self.page.js("[...document.querySelectorAll('.numbers dd')].map((x) => x.innerText)"), ["6", "4", "1", "3", "2"])
        self.assertEqual(self.result("workspace", "check", config)["records"], {})
        self.page.js("document.querySelector('details input').dispatchEvent(new Event('input'))")  # Something else was chosen, so the preview does not count any more.
        self.assertEqual(self.page.js("[...document.querySelectorAll('.foot .primary')].map((x) => x.innerText)"), [self.text("import.look")])
        self.press("import.look")
        self.says("fit.never")  # Nobody read these documents yet, so whoever goes on does it knowingly.
        self.press("import.anyway", "#page .foot button")
        self.says("import.done")
        self.assertEqual(self.result("workspace", "check", config)["records"]["claim"], 6)
        self.fine()

    def test_what_was_noticed_is_told_in_the_language_of_the_window(self):
        self.made()
        for language, words in (("en", "This earlier audit does not say when it was made."), ("ar", "لا يذكر هذا التدقيق السابق متى أُجري.")):
            self.open("/import", language=language)
            self.page.fill(".path input", str(ROOT / "examples/retention"))
            self.page.click("#page .foot .primary")
            self.page.wait("!!document.querySelector('.numbers')")
            self.assertIn(words, self.page.text("#page"))
        self.assertNotIn("audit does not say", self.page.text("#page"))
        self.fine()

    def test_an_earlier_audit_without_a_project_that_can_take_it(self):
        """Somebody who has a project is not sent to a new check, and a project that was never checked is not offered a preview that blames the file."""
        self.open("/import")
        self.says("import.none")
        self.assertIn("a project with the same documents", self.text("import.none"))
        self.press("open")
        self.at("/open")
        config = Path(self.made()["path"])
        shutil.rmtree(load_project(config).state)
        self.open("/import")
        self.says("import.fresh")
        self.assertEqual(self.page.js("[...document.querySelectorAll('.foot button')].map((x) => x.innerText)"), [self.text("cancel"), self.text("done.overview")])
        self.press("done.overview", "#page .primary")
        self.page.wait(f"location.hash === '#/project/{self.home.projects()[0]['id']}'")
        self.fine()

    def test_the_example_in_arabic(self):
        self.open("/example", language="ar")
        self.page.fill(".path input", str(self.mine))
        self.press("example.go")
        self.at("/new/done")
        self.judge_is_next()
        self.assertEqual({x.id for x in load_project(self.mine / self.text("example.name") / "project.toml").sources}, {"policy", "product", "help"})
        self.press("done.again")
        self.judge_is_next()
        self.fine()

    def test_every_page_in_both_languages_and_narrow(self):
        ident = self.made()["id"]
        for language in ("en", "ar"):
            self.open(language=language, look="light" if language == "ar" else "dark")
            self.assertEqual(self.page.js("document.documentElement.dir"), "rtl" if language == "ar" else "ltr")
            self.begin()
            for width in (1100, 400):
                self.page.size(width)
                for path in ("/new", "/new/decides", "/new/languages", "/new/place", "/new/summary", "/open", f"/folders/{ident}", "/import", "/example", "/"):
                    with self.subTest(path=path, language=language, width=width):
                        self.page.js(f"delete document.body.dataset.ready, location.hash = {json.dumps('#' + path)}")
                        self.page.wait("document.body.dataset.ready")
                        self.fine()
                        self.assertEqual(self.page.js("document.querySelectorAll('#page .primary').length"), 1)
                        self.assertEqual(self.page.js("document.querySelectorAll('#page h1').length"), 1)
                        self.assertNotIn("start.", self.page.text("#page"))
                        self.assertEqual(self.page.js("[...document.querySelectorAll('#page input, #page select')].filter((x) => !x.labels?.length && !x.ariaLabel).length"), 0)


if __name__ == "__main__":
    unittest.main()
