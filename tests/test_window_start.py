"""The first pages of the window: projects, a new check, the folders of this computer, an earlier audit and the example."""
from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tomllib
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests")]

from kazproof.app import sample, starting
from kazproof.domain.errors import InvalidInput
from kazproof.interfaces import cli
from kazproof.interfaces.window import home
from kazproof.interfaces.window.actions import PROJECT, option, start
from kazproof.permissions import load_permissions
from kazproof.project import load_project
from kazproof.storage.store import Store
from support import archive
from support.project import ProjectCase
from support.window import WindowCase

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
        self.assertEqual(sample.PROJECT.format(name='"sample-library"', moment='"2027-07-01T00:00:00Z"'), (base / "project.toml").read_text(encoding="utf-8"))
        self.cli("new", self.check, "--example")
        self.assertEqual(tree(self.check)["help/en/loans.md"], (base / "help/en/loans.md").read_bytes().replace(b"\r\n", b"\n"))
        self.assertIn("1 agrees, 1 conflict, 1 qualifier", self.cli("compare", self.check / "project.toml", code=1))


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

    def test_the_first_run_is_compare_and_audit(self):
        self.ask("person.set", person="Rana")
        told = self.made()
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
        self.home.permissions(Path(told["path"])).write_text("schema = 1\nproject = 'other'\n", encoding="utf-8")
        self.assertEqual(self.ask("projects.state", project=told["id"])["problem"], "permissions")
        self.job("folders.permit", project=told["id"], folders=[{"source": "documents", "path": str(self.base / "moved")}, {"source": "governing", "path": str(self.rules)}])
        self.assertEqual(self.ask("projects.state", project=told["id"])["problem"], "")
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

    def test_the_real_places_of_this_computer(self):
        """Only that they are folders. Their names stay here."""
        patch.stopall()
        for path in (*start._usual().values(), *start._drives()):
            self.assertTrue(path.is_absolute())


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
        for more, said in (({"archive": str(self.base / "nothing")}, "found no archive.json"), ({"archive": "audit"}, "whole path"), ({"archive": str(self.folder), "documents": "--json"}, "unknown source"), ({"archive": str(self.folder), "documents": "a=b"}, "unknown source"),
                           *(((({"archive": x}, "drive of this computer")) for x in NETWORK) if WINDOWS else ())):
            for action in ("import.try", "import.run"):
                self.assertIn(said, self.job(action, state="failed", project=self.project, **more)["error"])


if __name__ == "__main__":
    unittest.main()
