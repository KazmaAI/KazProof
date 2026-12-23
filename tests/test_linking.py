"""Statements about a command line in a workspace: linked to code, followed through changes, corrected by a person."""
from __future__ import annotations

from pathlib import Path
import shutil
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests")]

from kazproof.app import linking
from kazproof.evidence.links import DERIVED, decisions
from kazproof.project import load_project
from kazproof.storage.store import Store
from support import programs
from support.project import ProjectCase, source_toml

GUIDE = """# records export

`--days` defaults to 30 days.

`--limit` is at most 5000 rows.

`--compress` makes large files easier to send.

```console
$ records export out.csv --days 7
```

# records clean

`--keep-days` defaults to 14 days for `basic` and 90 days for `team`.
"""
ARABIC = """# records export

القيمة الافتراضية للخيار `--days` هي 30 يوما.
"""


class LinkingCase(ProjectCase):
    SOURCES = (source_toml("help", extra='locales = { ar = ["ar/**"] }'), source_toml("product", role="behavior"))

    def setUp(self):
        super().setUp()
        shutil.copytree(programs.FOLDER / "records/product", self.base / "product", ignore=shutil.ignore_patterns("__pycache__"))
        self.write("help/export.md", GUIDE)
        self.write("help/ar/export.md", ARABIC)
        self.configure(*self.SOURCES)
        self.cli("init", self.config)
        self.cli("snapshot", self.config)
        self.cli("extract", self.config)
        self.first = self.run_json("audit", self.config, code=None)

    def store(self) -> Store:
        store = Store.open(load_project(self.config).state, readonly=True)
        self.addCleanup(store.close)
        return store

    def edit(self, name: str, old: str, new: str) -> None:
        path = self.base / name
        text = path.read_text(encoding="utf-8")
        self.assertIn(old, text)
        self.write(name, text.replace(old, new))

    def watch(self, code: int | None = None) -> dict:
        return self.result("watch", self.config, code=code)

    def claim(self, text: str) -> str:
        found = [x for x in self.result("statements", self.config)["statements"] if text in x["text"]]
        self.assertEqual(len(found), 1, (text, found))
        return found[0]["claim"]

    def verdicts(self) -> dict[str, str]:
        with Store.open(load_project(self.config).state, readonly=True) as store:
            result = {}
            for decision in decisions(store):
                occurrence = store.get(decision.occurrence.partition("@")[0])
                result[store.get(occurrence.claim).text] = decision.verdict
            return result

    def bindings(self, claim: str) -> list[tuple[str, str | None]]:
        with Store.open(load_project(self.config).state, readonly=True) as store:
            return sorted((b.role, b.method) for b in store.referrers(claim, kind="binding"))


class FirstAuditTests(LinkingCase):
    def test_every_sentence_gets_the_answer_of_the_code(self):
        self.assertEqual(self.verdicts(), {
            "--days defaults to 30 days.": "supported", "--limit is at most 5000 rows.": "supported", "--compress makes large files easier to send.": "insufficient",
            "records export out.csv --days 7": "supported", "--keep-days defaults to 14 days for basic": "supported", "[--keep-days defaults to] 90 days for team": "supported",
            "القيمة الافتراضية للخيار --days هي 30 يوما.": "supported"})
        waiting = self.result("review", "list", self.config)["items"]
        self.assertEqual([x["text"] for x in waiting], ["--compress makes large files easier to send."])

    def test_the_proof_names_the_code(self):
        found = self.result("explain", self.config, self.claim("--days defaults to 30"))
        text = self.cli("explain", self.config, self.claim("--days defaults to 30"))
        self.assertEqual(found["occurrences"][0]["questions"][0]["decision"]["verdict"], "supported")
        self.assertIn("cli.py", text)
        self.assertIn("store/settings.toml", text)
        self.assertIn("--days", [x for x in self.cli("uses", self.config, "product/store/settings.toml").splitlines() if "--days" in x][0])

    def test_nothing_new_writes_nothing(self):
        before = self.store().count("binding"), self.store().last_change(("claim", "occurrence", "binding", "selector", "evidence", "decision"))
        for _ in range(2):
            self.assertEqual(self.watch(code=0)["direct"], [])
        self.assertEqual((self.store().count("binding"), self.store().last_change(("claim", "occurrence", "binding", "selector", "evidence", "decision"))), before)

    def test_wrong_pages_fail(self):
        """The same audit with one wrong word in each sentence."""
        for old, new in (("30 days.", "14 days."), ("5000 rows", "4000 rows"), ("--days 7", "--day-count 7"), ("90 days for `team`", "14 days for `team`")):
            self.edit("help/export.md", old, new)
        self.edit("help/ar/export.md", "30", "20")
        self.watch(code=1)
        self.assertEqual({k: v for k, v in self.verdicts().items() if v != "contradicted"},
                         {"--compress makes large files easier to send.": "insufficient", "--keep-days defaults to 14 days for basic": "supported"})
        self.assertEqual(self.verdicts()["[--keep-days defaults to] 14 days for team"], "contradicted")


class ChangeTests(LinkingCase):
    def test_a_default_in_another_file(self):
        self.edit("product/store/settings.toml", "days = 30", "days = 14")
        report = self.watch(code=1)
        self.assertEqual(sorted((x["before"], x["after"]) for x in report["direct"]), [("supported", "contradicted")] * 2)  # English and Arabic
        self.assertEqual({x["path"][0]["origin"] for x in report["direct"]}, {"path:product store/settings.toml"})
        self.edit("product/store/settings.toml", "days = 14", "days = 30")
        self.assertEqual(sorted(x["after"] for x in self.watch()["direct"]), ["supported"] * 2)
        with Store.open(load_project(self.config).state, readonly=True) as store:  # A good answer never closes a finding.
            self.assertEqual({f.status for f in store.heads("finding")}, {"awaiting_verification"})

    def test_an_edit_without_meaning_changes_no_answer(self):
        self.edit("product/cli.py", "if __name__", "# A comment\n\nif __name__")
        before = self.store().last_change(("evidence", "decision"))
        self.assertEqual(self.watch(code=0)["direct"], [])
        self.assertEqual(self.store().last_change(("evidence", "decision")), before)
        self.edit("product/cli.py", "import argparse\n", "# Another one\n\nimport argparse\n")
        self.assertEqual(self.watch(code=0)["direct"], [])
        self.assertGreater(self.store().last_change(("evidence",)), before)  # The options moved down.
        self.assertLessEqual(self.store().last_change(("decision",)), before)

    def test_a_person_s_decision_survives_edits_of_other_code(self):
        claim = self.claim("--compress")
        self.cli("review", "decide", self.config, claim, "--verdict", "supported", "--reason", "smaller files", "--actor", "sam")
        self.edit("product/cli.py", "def run_purge(args):\n", "def run_purge(args):\n    check(args.before)\n")
        self.watch()
        self.assertEqual(self.verdicts()["--compress makes large files easier to send."], "supported")
        self.edit("product/cli.py", '"write a zip archive"', '"write no archive"')
        self.watch()
        self.assertEqual([x["kind"] for x in self.result("review", "list", self.config)["items"]], ["recheck"])

    def test_a_renamed_option(self):
        self.edit("product/cli.py", '"--days", "-d"', '"--last", "-d"')
        self.edit("product/cli.py", "args.days", "args.last")
        report = self.watch(code=1)
        self.assertEqual({(x["before"], x["after"]) for x in report["direct"]}, {("supported", "contradicted")})
        self.assertEqual(len(report["direct"]), 3)  # Two sentences and the example.
        self.assertIn("has no option --days", str(report["direct"]))

    def test_a_deleted_program_is_noticed(self):
        (self.base / "product/cli.py").unlink()
        report = self.watch(code=None)
        self.assertEqual({x["before"] for x in report["direct"]} & {"supported"}, {"supported"})
        self.assertNotIn("supported", self.verdicts().values())

    def test_a_second_command_with_the_option(self):
        """The page names no command, so the sentence speaks of all that have the option."""
        self.write("help/limits.md", "# Limits of records\n\nNever pass more than 5000 rows to `--limit`.\n")
        self.watch()
        claim = self.claim("Never pass")
        self.assertEqual(self.bindings(claim), [("decisive", DERIVED)])
        self.edit("product/cli.py", 'serve.add_argument("--trace"', 'serve.add_argument("--limit", type=int, default=5)\n    serve.add_argument("--trace"')
        self.watch()
        self.assertEqual(self.bindings(claim), [("decisive", DERIVED), ("none", DERIVED)])
        self.assertEqual(self.verdicts()["Never pass more than 5000 rows to --limit."], "insufficient")

    def test_a_program_in_another_file_keeps_its_link(self):
        shutil.move(self.base / "product/cli.py", self.base / "product/main.py")
        self.assertEqual([x for x in self.watch(code=None)["direct"] if x["after"] != "supported"], [])
        self.assertEqual(self.bindings(self.claim("--limit is at most")), [("decisive", DERIVED)])
        self.assertEqual(self.verdicts()["--limit is at most 5000 rows."], "supported")

    def test_an_edited_sentence_is_linked_again(self):
        self.edit("help/export.md", "`--limit` is at most 5000 rows.", "`--format` accepts only `csv`.")
        self.watch(code=1)
        self.assertEqual({k: v for k, v in self.verdicts().items() if "format" in k}, {"--format accepts only csv.": "contradicted"})
        self.assertNotIn("--limit is at most 5000 rows.", self.verdicts())

    def test_another_heading_moves_the_link(self):
        self.edit("help/export.md", "# records clean", "# records serve")
        self.watch(code=1)
        self.assertEqual(self.verdicts()["--keep-days defaults to 14 days for basic"], "contradicted")
        self.assertEqual(self.bindings(self.claim("--keep-days defaults to 14")), [("decisive", DERIVED), ("none", DERIVED)])

    def test_a_command_below_a_comment_is_checked(self):
        self.edit("help/export.md", "```console\n$ records export out.csv --days 7\n", "```sh\n# The last week\nrecords export out.csv --since 7\n")
        self.watch(code=1)
        self.assertEqual(self.verdicts()["records export out.csv --since 7"], "contradicted")
        self.assertNotIn("The last week", self.verdicts())

    def test_a_removed_sentence_leaves_the_totals(self):
        self.edit("help/export.md", "$ records export out.csv --days 7\n", "$ records export out.csv --since 7\n")
        self.watch(code=1)
        self.assertEqual(self.verdicts()["records export out.csv --since 7"], "contradicted")
        self.edit("help/export.md", "```console\n$ records export out.csv --since 7\n```\n", "")
        self.edit("help/export.md", "`--limit` is at most 5000 rows.\n", "")
        self.watch()
        self.assertNotIn("--limit is at most 5000 rows.", self.verdicts())
        self.assertEqual([x["text"] for x in self.result("review", "list", self.config)["items"] if x["kind"] == "recheck"], ["records export out.csv --since 7"])  # It has an open finding.
        self.cli("review", "remove", self.config, self.claim("--since 7"), "--reason", "the example was wrong", "--actor", "sam")
        self.assertNotIn("records export out.csv --since 7", self.verdicts())
        self.assertEqual(self.store().problems(), [])


class PersonTests(LinkingCase):
    def test_a_link_by_a_person_wins(self):
        claim = self.claim("--compress")
        self.edit("product/store/settings.toml", "days = 30", "days = 30\nzip = true")
        self.cli("snapshot", self.config)
        report = self.result("review", "link", self.config, claim, "--source", "product", "--path", "store/settings.toml", "--key", "retention.zip", "--reason", "the real setting", "--actor", "sam")
        self.assertEqual(report["place"], "product/store/settings.toml:3 retention.zip")
        self.watch()
        self.assertEqual(self.bindings(claim), [("decisive", None), ("none", DERIVED)])
        self.watch()
        self.assertEqual(self.bindings(claim), [("decisive", None), ("none", DERIVED)])

    def test_a_refused_link_is_not_made_again(self):
        self.edit("help/export.md", "`--compress` makes large files easier to send.", "`--colour` is a common option.")
        self.watch(code=1)
        claim = self.claim("--colour")
        self.assertEqual(self.verdicts()["--colour is a common option."], "contradicted")
        self.cli("review", "unlink", self.config, claim, "--reason", "it speaks of other tools", "--actor", "sam")
        self.watch()
        self.assertNotIn("--colour is a common option.", self.verdicts())
        self.edit("product/cli.py", "import os\n", "import os\nimport json\n")
        self.watch()
        self.assertEqual(self.bindings(claim), [("none", None)])
        with Store.open(load_project(self.config).state, readonly=True) as store:
            self.assertEqual([f.status for f in store.heads("finding")], ["awaiting_verification"])

    def test_link_to_an_option_by_name(self):
        self.edit("help/export.md", "`--compress` makes large files easier to send.", "Exports go back 30 days.")
        self.watch()
        claim = self.claim("Exports go back 30 days")
        self.assertEqual(self.bindings(claim), [])
        self.cli("review", "link", self.config, claim, "--source", "product", "--option", "records export --days", "--reason", "same default", "--actor", "sam")
        self.watch(code=None)
        self.assertEqual(self.bindings(claim), [("decisive", None)])
        self.assertIn("Exports go back 30 days.", self.verdicts())

    def test_wrong_links_are_refused(self):
        claim = self.claim("--compress")
        base = ("review", "link", self.config, claim, "--reason", "x", "--actor", "sam", "--source")
        for more, said in ((("none", "--path", "a"), "unknown source"), (("product",), "--path or --option"), (("product", "--path", "none.py"), "none.py"),
                           (("product", "--path", "store/settings.toml", "--key", "retention.weeks"), "no key matches"), (("product", "--option", "records export --nothing"), "--nothing")):
            with self.subTest(said):
                self.cli(*base, *more, code=2)
                self.assertIn(said, self.stderr)
        self.cli("review", "unlink", self.config, self.claim("--days defaults"), "--question", "obligation", "--reason", "x", "--actor", "sam", code=2)
        self.assertEqual(self.bindings(claim), [("decisive", DERIVED)])


class SourceTests(ProjectCase):
    def start(self, first: str, second: str, page: str = "# tool\n\n`--days` defaults to 3 days.\n") -> dict[str, str]:
        self.write("one/tool.py", first)
        self.write("two/tool.py", second)
        self.write("help/a.md", page)
        self.configure(source_toml("help"), source_toml("one", role="behavior"), source_toml("two", role="behavior"))
        self.cli("init", self.config)
        self.cli("snapshot", self.config)
        self.cli("extract", self.config)
        self.cli("audit", self.config, code=None)
        return LinkingCase.verdicts(self)

    @staticmethod
    def program(value: int, name: str = "tool") -> str:
        return f"import argparse\nparser = argparse.ArgumentParser(prog='{name}')\nparser.add_argument('--days', type=int, default={value})\nargs = parser.parse_args()\nprint(args.days)\n"

    def test_two_sources_with_one_program_name(self):
        self.assertEqual(self.start(self.program(3), self.program(5)), {"--days defaults to 3 days.": "conflict"})

    def test_two_sources_that_agree(self):
        self.assertEqual(self.start(self.program(3), self.program(3)), {"--days defaults to 3 days.": "supported"})

    def test_a_certain_link_beats_a_guess(self):
        page = "# tool\n\n`--days` defaults to 3 days.\n\nThe page of `other` describes another program.\n"
        self.assertEqual(self.start(self.program(3), self.program(5, "other"), page), {"--days defaults to 3 days.": "supported"})

    def test_another_program_does_not_answer(self):
        self.assertEqual(self.start(self.program(3), self.program(5, "other")), {"--days defaults to 3 days.": "supported"})


class InterruptionTests(ProjectCase):
    def test_an_interrupted_run_ends_with_the_same_links(self):
        shutil.copytree(programs.FOLDER / "records/product", self.base / "work/product", ignore=shutil.ignore_patterns("__pycache__"))
        for number in range(4):
            self.write(f"work/help/p{number}.md", f"# records export\n\n`--days` defaults to {number + 28} days.\n")
        self.configure(*LinkingCase.SOURCES)
        self.config = Path(shutil.move(self.config, self.base / "work/project.toml"))
        self.cli("init", self.config)
        self.cli("snapshot", self.config)
        self.cli("extract", self.config)
        twin = Path(shutil.copytree(self.base / "work", self.base / "twin")) / "project.toml"
        self.cli("audit", twin, code=3)  # Most options of the program are in no document.
        original, calls = linking._save, iter(range(100))

        def failing(*args):
            if next(calls) == 2:
                raise KeyboardInterrupt
            return original(*args)
        with patch.object(linking, "PAGES", 1), patch.object(linking, "_save", failing):
            self.cli("audit", self.config, code=130)
        self.cli("audit", self.config, code=3)

        def state(config: Path) -> list[tuple[str, str, str]]:
            with Store.open(load_project(config).state, readonly=True) as store:
                return sorted((store.get(b.claim).text, b.selector, b.role) for b in store.heads("binding"))
        self.assertEqual(len(state(twin)), 4)
        self.assertEqual(state(self.config), state(twin))
        self.assertEqual(sorted(LinkingCase.verdicts(self).values()), ["contradicted"] * 3 + ["supported"])


if __name__ == "__main__":
    unittest.main()
