"""File and Git capture. Everything that was not read must stay visible."""
from __future__ import annotations

import ast
import os
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests")]

from kazproof.domain.errors import Incomplete, InvalidInput
from kazproof.project import load_project
from kazproof.sources import files, git, manifest, programs, select
from support.project import GIT, ProjectCase, source_toml


class SelectTests(unittest.TestCase):
    def test_glob_segments(self):
        for pattern, yes, no in [("**/*.md", ["a.md", "x/y/a.md"], ["a.mdx", "a.md/x"]),
                                 ("docs/*.md", ["docs/a.md"], ["docs/x/a.md", "docs2/a.md"]),
                                 ("docs/**", ["docs/a", "docs/x/y"], ["docs", "adocs/x"]),
                                 ("a?c.txt", ["abc.txt"], ["ac.txt", "a/c.txt"]),
                                 ("**/دليل.md", ["دليل.md", "ar/دليل.md"], ["دليل2.md"]),
                                 ("a[1].md", ["a[1].md"], ["a1.md"])]:
            for path in yes:
                self.assertTrue(select.matches(pattern, path), (pattern, path))
            for path in no:
                self.assertFalse(select.matches(pattern, path), (pattern, path))
        for bad in ("", "/abs", "../x", "a//b", "a**b", "a\\b"):
            with self.subTest(bad=bad), self.assertRaises(InvalidInput):
                select.check(bad)


class FileCaptureTests(ProjectCase):
    def prepare(self, extra=""):
        self.write("help/guide.md", "# Guide\nRetention is 30 days.\n")
        self.write("help/ar/دليل.md", "مدة الاحتفاظ ٣٠ يومًا.\n")
        self.write("help/logo.png", b"\x89PNG\r\n\x1a\n\0\0")
        self.write("help/node_modules/pkg/readme.md", "ignored")
        self.write("help/draft.tmp", "ignored too")
        self.configure(source_toml("help", extra='exclude = ["**/*.tmp"]\nlocales = { ar = ["ar/**"] }\n' + extra))
        self.cli("init", self.config)

    def test_capture_is_complete_stable_and_idempotent(self):
        self.prepare()
        report = self.result("snapshot", self.config)["sources"][0]
        self.assertEqual((report["completeness"], report["artifacts"], report["changed"]), ("complete", 3, True))
        listing = self.result("sources", self.config, "--source", "help", "--entries")["sources"][0]
        entries = {e["path"]: e for e in listing["entries"]}
        self.assertEqual(entries["logo.png"]["status"], "binary")
        self.assertEqual(entries["ar/دليل.md"]["language"], "ar")
        self.assertEqual(entries["guide.md"]["language"], "en")
        self.assertEqual({i["path"]: i["rule"] for i in listing["ignored"]},
                         {"draft.tmp": "**/*.tmp", "node_modules": "node_modules/**"})
        again = self.result("snapshot", self.config)["sources"][0]
        self.assertFalse(again["changed"])
        self.assertEqual(again["snapshot"], report["snapshot"])
        self.assertEqual(self.result("workspace", "check", self.config)["records"]["snapshot"], 1)

    def test_oversized_file_is_a_gap(self):
        self.prepare("max_file_bytes = 20\n")
        envelope = self.run_json("snapshot", self.config, code=3)
        self.assertEqual(envelope["completeness"], "partial")
        gaps = envelope["result"]["sources"][0]["gaps"]
        self.assertEqual([(g["subject"], g["reason"]) for g in gaps], [("ar/دليل.md", "too_large"), ("guide.md", "too_large")])

    def test_unstable_and_unreadable_files_are_gaps(self):
        self.prepare()
        source = load_project(self.config).sources[0]
        original = files._read

        def flaky(path, limit):
            if path.name == "guide.md":
                raise files.Unstable
            if path.name == "logo.png":
                raise PermissionError(13, "denied")
            return original(path, limit)
        with patch.object(files, "_read", flaky):
            taken = files.capture(source, "en", lambda data: "0" * 64)
        self.assertEqual({e.path: e.status for e in taken.entries}["guide.md"], "changed_while_reading")
        self.assertEqual({g.subject: g.reason for g in taken.gaps}, {"guide.md": "changed_while_reading", "logo.png": "unreadable"})
        self.assertEqual(taken.completeness, "partial")

    def test_file_edited_during_the_read_is_detected(self):
        self.prepare()
        path = self.base / "help/guide.md"
        real = os.fstat
        calls = []

        def moving(handle):
            info = real(handle)
            calls.append(1)
            return os.stat_result([*info[:6], info.st_size + len(calls), *info[7:10]])
        with patch.object(files.os, "fstat", moving), self.assertRaises(files.Unstable):
            files._read(path, 1000)

    def test_small_files_do_not_reserve_the_limit(self):
        import tracemalloc
        path = self.write("help/guide.md", "x" * 100)
        tracemalloc.start()
        self.addCleanup(tracemalloc.stop)
        files._read(path, 500_000_000)
        self.assertLess(tracemalloc.get_traced_memory()[1], 1_000_000)

    def test_missing_root_keeps_other_sources_and_infers_no_deletion(self):
        self.write("help/guide.md", "Text\n")
        self.configure(source_toml("help"), source_toml("policy", role="obligation"))
        self.cli("init", self.config)
        report = {s["source"]: s for s in self.result("snapshot", self.config, code=3)["sources"]}
        self.assertEqual(report["help"]["completeness"], "complete")
        self.assertIsNone(report["policy"]["snapshot"])
        self.assertEqual(report["policy"]["gaps"][0]["reason"], "source_unavailable")

    def test_links_are_never_followed(self):
        self.write("outside/secret.md", "secret")
        self.write("help/guide.md", "Text\n")
        try:
            (self.base / "help/link.md").symlink_to(self.base / "outside/secret.md")
        except OSError:
            self.skipTest("symlink creation unavailable")
        self.configure(source_toml("help"))
        self.cli("init", self.config)
        gaps = self.result("snapshot", self.config, code=3)["sources"][0]["gaps"]
        self.assertEqual([(g["subject"], g["reason"]) for g in gaps], [("link.md", "link")])
        self.configure(source_toml("help", extra='exclude = ["link.md"]'))
        self.cli("snapshot", self.config)

    def test_configuration_rejects_unsafe_selection(self):
        self.write("help/guide.md", "x")
        for extra, field in [('include = ["../x"]', "include"), ('max_file_bytes = 0', "max_file_bytes"),
                             ('include = []', "include"), ('revision = "main"', "revision"),
                             ('approval = "maybe"', "approval"), ('scope = { planet = ["x"] }', "scope"),
                             ('locales = { xx = ["a"] }', "locales"), ('effective_from = "soon"', "effective"),
                             ('surprise = 1', "surprise")]:
            with self.subTest(extra=extra):
                self.configure(source_toml("help", extra=extra))
                self.cli("snapshot", self.config, code=2)
                self.assertIn(field, self.stderr)


class ProgramTests(ProjectCase):
    """The working folder can be the project under review, and Windows looks there first."""

    def plant(self, folder: str, name: str = "git") -> str:
        path = self.write(f"{folder}/{name}{'.exe' if sys.platform == 'win32' else ''}", b"")
        path.chmod(0o755)
        return str(path)

    def setUp(self):
        super().setUp()
        self.addCleanup(os.chdir, os.getcwd())

    def search(self, *folders: str):
        return patch.dict(os.environ, {"PATH": os.pathsep.join(folders)})

    def test_a_program_in_the_working_folder_is_never_started(self):
        planted, real = self.plant("project"), self.plant("tools")
        os.chdir(Path(planted).parent)
        with patch.dict(os.environ):
            os.environ.pop("NoDefaultCurrentDirectoryInExePath", None)
            with self.search("", ".", os.path.join("..", "project"), str(Path(real).parent)):
                self.assertEqual(programs.find("git"), real)
            with self.search("", "."):
                self.assertIsNone(programs.find("git"))
                with self.assertRaisesRegex(Incomplete, "git program is not installed"):
                    git.run(self.base, "status")

    def test_the_first_folder_wins(self):
        one, other = self.plant("one"), self.plant("other")
        (self.base / "empty" / Path(one).name).mkdir(parents=True)  # A folder with this name is no program.
        with self.search(str(self.base / "empty"), str(Path(one).parent), str(Path(other).parent)):
            self.assertEqual(programs.find("git"), one)

    def test_what_belongs_to_windows_has_its_whole_path(self):
        with patch.dict(os.environ, {"SYSTEMROOT": r"D:\Win"}):
            self.assertTrue(programs.of_windows("taskkill").startswith(r"D:\Win"))

    def test_no_program_is_started_by_its_name(self):
        """Every call has to name a path that `find`, `of_windows` or the operator gave."""
        found = []
        for path in (ROOT / "src").rglob("*.py"):
            for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
                if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr in ("run", "Popen", "call", "check_output", "check_call", "which", "system", "startfile"):
                    first = node.args[0] if node.args else None
                    if isinstance(first, ast.List) and first.elts and isinstance(first.elts[0], ast.Constant) or node.func.attr in ("which", "startfile"):
                        found.append(f"{path.name}:{node.lineno}")
        self.assertEqual(found, [])


class ManifestDiffTests(unittest.TestCase):
    def build(self, **entries):
        return manifest.Manifest(source="s", adapter="files", adapter_version="1", revision="r", policy={}, entries=tuple(
            manifest.Entry(path=k.replace("__", "/"), status="captured", blob=v * 64, size=1) for k, v in sorted(entries.items())))

    def test_changes_are_classified(self):
        old = self.build(keep="a", edit="b", move="c", gone="d", twin1="e", twin2="e")
        new = self.build(keep="a", edit="f", sub__move="c", fresh="9", sub__twin1="e", sub__twin2="e")
        diff = manifest.diff(old, new)
        self.assertEqual(diff.modified, ("edit",))
        self.assertEqual(diff.renamed, (("move", "sub/move"),))
        self.assertEqual(diff.removed, ("gone", "twin1", "twin2"))
        self.assertEqual(diff.added, ("fresh", "sub/twin1", "sub/twin2"))
        self.assertEqual(diff.ambiguous, (("twin1", ("sub/twin1", "sub/twin2")), ("twin2", ("sub/twin1", "sub/twin2"))))
        self.assertFalse(manifest.diff(old, old).changed)

    def test_partial_target_never_proves_deletion(self):
        old = self.build(keep="a", gone="b")
        new = manifest.Manifest(source="s", adapter="files", adapter_version="1", revision="r", policy={}, entries=(old.entries[1],),
                                gaps=(manifest.Gap(subject="*", reason="listing_interrupted"),))
        diff = manifest.diff(old, new)
        self.assertEqual((diff.removed, diff.unknown), ((), ("gone",)))

    def test_round_trip_and_tampering(self):
        item = self.build(a="a", b="b")
        text = item.encode()
        self.assertEqual(manifest.Manifest.decode(text), item)
        for bad in (text.replace(b'"schema":1', b'"schema":9'), text.replace(b'"path":"a"', b'"path":"../a"'), b"[]",
                    text.replace(b'"path":"b"', b'"path":"a"')):
            with self.assertRaises(InvalidInput):
                manifest.Manifest.decode(bad)


@unittest.skipUnless(GIT, "git executable unavailable")
class GitCaptureTests(ProjectCase):
    def prepare(self):
        self.write("product/settings.toml", "[retention]\ndays = 30\n")
        self.write("product/docs/old.md", "same body\n")
        self.write("product/.gitignore", "secret.txt\n")
        self.write("product/secret.txt", "never committed")
        self.first = self.commit("product")
        self.write("product/settings.toml", "[retention]\ndays = 14\n")
        (self.base / "product/docs/old.md").rename(self.base / "product/docs/new.md")
        self.second = self.commit("product")

    def sources(self, *revisions):
        return [source_toml(f"product-{i}", "git", "product", "behavior", f'revision = "{rev}"')
                for i, rev in enumerate(revisions, 1)]

    def test_two_revisions_of_one_repository(self):
        self.prepare()
        self.write("product/uncommitted.md", "working copy only")
        self.configure(*self.sources(self.first, "main"))
        self.cli("init", self.config)
        report = self.result("snapshot", self.config)["sources"]
        self.assertEqual([s["revision"] for s in report], [self.first, self.second])
        listing = self.result("sources", self.config, "--entries")["sources"]
        paths = [[e["path"] for e in s["entries"]] for s in listing]
        self.assertEqual(paths, [[".gitignore", "docs/old.md", "settings.toml"], [".gitignore", "docs/new.md", "settings.toml"]])
        self.assertEqual(self.git("product", "status", "--porcelain"), "?? uncommitted.md")

    def test_missing_revision_names_the_problem(self):
        self.prepare()
        self.configure(*self.sources("v9", "main"))
        self.cli("init", self.config)
        report = self.result("snapshot", self.config, code=3)["sources"]
        self.assertEqual(report[0]["gaps"][0]["reason"], "missing_revision")
        self.assertIn("v9", report[0]["gaps"][0]["detail"])
        self.assertEqual(report[1]["completeness"], "complete")

    def test_an_object_that_is_missing(self):
        """An incomplete clone knows the name of a file and not its size."""
        self.prepare()
        self.configure(*self.sources("main"))
        name = self.git("product", "rev-parse", "main:docs/new.md")
        path = self.base / "product/.git/objects" / name[:2] / name[2:]
        path.chmod(0o666)
        path.unlink()
        self.cli("init", self.config)
        report = self.result("snapshot", self.config, code=3)["sources"]
        self.assertIn(f"git object {name} is missing, the clone is incomplete", report[0]["gaps"][0]["detail"])

    def test_option_like_revision_is_rejected(self):
        self.prepare()
        self.configure(*self.sources("--output=x"))
        self.cli("snapshot", self.config, code=2)
        self.assertIn("revision", self.stderr)

    def test_pointer_files_and_submodules_are_gaps(self):
        self.prepare()
        self.write("product/big.bin", "version https://git-lfs.github.com/spec/v1\noid sha256:" + "0" * 64 + "\nsize 9\n")
        self.git("product", "add", "-A")
        self.git("product", "update-index", "--add", "--cacheinfo", f"160000,{self.first},vendor/lib")
        self.git("product", "commit", "-qm", "links")
        self.configure(*self.sources("main"))
        self.cli("init", self.config)
        gaps = self.result("snapshot", self.config, code=3)["sources"][0]["gaps"]
        self.assertEqual({g["subject"]: g["reason"] for g in gaps}, {"big.bin": "pointer", "vendor/lib": "submodule"})

    def test_repository_configuration_cannot_run_programs(self):
        self.prepare()
        marker = self.base / "marker.txt"
        self.git("product", "config", "core.fsmonitor", f"echo run > '{marker}'")
        self.git("product", "config", "core.pager", f"echo run > '{marker}'")
        self.configure(*self.sources("main"))
        self.cli("init", self.config)
        self.cli("snapshot", self.config)
        self.assertFalse(marker.exists())

    def test_project_root_can_be_its_own_repository(self):
        self.write("docs/guide.md", "Text\n")
        self.configure(source_toml("self", "git", ".", "publication", 'revision = "HEAD"\ninclude = ["docs/**"]'))
        self.commit(".")
        self.cli("init", self.config)
        self.assertEqual(self.result("snapshot", self.config)["sources"][0]["artifacts"], 1)


if __name__ == "__main__":
    unittest.main()
