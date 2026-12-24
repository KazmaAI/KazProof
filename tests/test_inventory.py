"""Public names without a statement, internal names with a reason, and duties that only the product can meet."""
from __future__ import annotations

import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests")]

from kazproof.app import auditing
from kazproof.domain import records as r
from kazproof.domain.errors import InvalidInput
from kazproof.extract import flow
from kazproof.evidence.inventory import Catalog, Mentions, Public, covers
from kazproof.project import load_project
from kazproof.storage.store import Store
from support.project import GIT, ProjectCase, source_toml

PROGRAM = '''"""Keep notes."""
import argparse


def main():
    parser = argparse.ArgumentParser(prog="notes", description="Keep notes")
    commands = parser.add_subparsers(dest="command", required=True)
    add = commands.add_parser("add", help="write a note")
    add.add_argument("text", help="text of the note")
    add.add_argument("--days", type=int, default=30, help="days to keep the note")
    find = commands.add_parser("find", help="search for notes")
    find.add_argument("--limit", type=int, default=20, help="largest number of notes")
    args = parser.parse_args()
    if args.command == "add":
        return save(args.text, args.days)
    return search(args.limit)


main()
'''
GUIDE = """# Command line of notes

## notes add

`--days` defaults to 30 days.

```console
$ notes add "Buy milk"
```

## notes find

`--limit` defaults to 20 notes.
"""
NEW = '    find.add_argument("--colour", help="show only notes of this colour")\n'


class SurfaceCase(ProjectCase):
    SOURCES = (source_toml("help", extra='locales = { ar = ["ar/**"] }'), source_toml("product", role="behavior"))
    EXTRA = ""

    def setUp(self):
        super().setUp()
        self.write("product/notes.py", PROGRAM)
        self.write("help/notes.md", GUIDE)
        self.prepare()
        self.configure(*self.SOURCES, rules=self.EXTRA)
        self.cli("init", self.config)
        self.cli("snapshot", self.config)
        self.cli("extract", self.config)
        self.cli("audit", self.config, code=None)

    def prepare(self) -> None:
        pass

    def edit(self, name: str, old: str, new: str) -> None:
        text = (self.base / name).read_text(encoding="utf-8")
        self.assertIn(old, text)
        self.write(name, text.replace(old, new))

    def add_option(self, line: str = NEW) -> None:
        self.edit("product/notes.py", "    args = parser.parse_args()\n", line + "    args = parser.parse_args()\n")
        if line == NEW:
            self.edit("product/notes.py", "search(args.limit)", "search(args.limit, args.colour)")

    def watch(self, code: int | None = None) -> dict:
        return self.result("watch", self.config, code=code)

    def names(self, code: int | None = None, *more: str) -> dict[str, str]:
        return {x["name"]: x["status"] for x in self.result("inventory", self.config, *more, code=code)["names"]}

    def findings(self) -> list[r.Finding]:
        with Store.open(load_project(self.config).state, readonly=True) as store:
            return list(store.heads("finding"))


class NewOptionTests(SurfaceCase):
    def test_a_complete_guide_leaves_nothing_open(self):
        self.assertEqual(set(self.names(code=0).values()), {"documented", "example"})
        self.cli("audit", self.config, code=0)
        self.assertEqual(self.names()["notes add <text>"], "example")

    def test_a_new_option_without_any_statement_is_reported_once(self):
        self.add_option()
        report = self.watch(code=1)
        self.assertEqual([(x["name"], x["kind"], x["line"], x["mentioned"]) for x in report["undocumented"]], [("notes find --colour", "option", 13, [])])
        self.assertEqual(report["direct"], [])  # Every existing sentence is still right.
        self.assertEqual(report["standing"]["undocumented"], 1)
        again = self.run_json("watch", self.config, code=0)
        self.assertEqual((again["result"]["undocumented"], again["result"]["standing"]["undocumented"]), ([], 1))
        self.assertIn("1 public name in no document", self.cli("watch", self.config))
        self.assertIn("notes find --colour  option  product/notes.py:13", self.cli("inventory", self.config, code=1))

    def test_it_keeps_the_audit_incomplete_and_a_baseline_from_a_clean_label(self):
        self.add_option()
        self.assertIn("public names in no document", self.cli("audit", self.config, code=3))
        found = self.result("baseline", "freeze", self.config)["blockers"]
        self.assertIn(("public names that no document describes", 1, ["product: notes find --colour"]), [(x["reason"], x["count"], x["examples"]) for x in found])
        self.assertNotIn("pages with an incomplete review", [x["reason"] for x in found])

    def test_a_sentence_closes_the_gap(self):
        self.add_option()
        self.watch(code=1)
        self.edit("help/notes.md", "`--limit` defaults", "`--colour` shows only notes of this colour.\n\n`--limit` defaults")
        self.assertEqual(self.watch(code=0)["standing"]["undocumented"], 0)
        self.edit("help/notes.md", "`--colour` shows only notes of this colour.\n\n", "")
        self.assertEqual([x["name"] for x in self.watch(code=1)["undocumented"]], ["notes find --colour"])  # Its last statement is gone.

    def test_a_draft_does_not_document_it(self):
        self.add_option()
        self.write("help/next.md", "---\nstatus: draft\n---\n# notes find\n\n`--colour` shows only notes of this colour.\n")
        self.assertEqual([x["name"] for x in self.watch(code=1)["undocumented"]], ["notes find --colour"])

    def test_a_summary_of_the_usage_is_no_statement(self):
        self.add_option()
        self.write("help/usage.md", "# Summary of notes\n\n```text\nusage: notes find [--limit N] [--colour NAME]\n```\n")
        self.assertEqual(self.watch(code=None)["undocumented"][0]["mentioned"], ["help/usage.md:4"])
        self.assertIn("only named at help/usage.md:4", self.cli("inventory", self.config, code=None))

    def test_a_list_of_names_is_no_statement(self):
        self.add_option()
        self.write("help/index.md", "# Options of notes find\n\n- [`--limit`](notes.md#limit)\n- [`--colour`](notes.md#colour)\n- `notes find --colour`\n")
        self.assertEqual([x["name"] for x in self.watch(code=1)["undocumented"]], ["notes find --colour"])

    def test_a_whole_command_is_one_line(self):
        self.add_option('    drop = commands.add_parser("drop", help="delete a note")\n    drop.add_argument("--all", action="store_true", help="delete every note")\n'
                        '    drop.add_argument("--ask", action="store_true", help="ask first")\n')
        text = self.cli("watch", self.config, code=1)
        self.assertIn("In no document: 3 new public names\n  notes drop  command and 2 names below it  product/notes.py:13\n", text)
        self.assertNotIn("--all", text)

    def test_a_declaration_that_commands_share_needs_one_description(self):
        self.add_option('    for command in (add, find):\n        command.add_argument("--json", action="store_true", help="print JSON")\n')
        self.assertEqual(len(self.watch(code=1)["undocumented"]), 2)
        self.assertIn("notes add --json  option, also in 1 other command  product/notes.py:14", self.cli("inventory", self.config, code=1))
        self.edit("help/notes.md", "`--limit` defaults", "`--json` prints JSON.\n\n`--limit` defaults")
        self.watch()
        self.assertEqual({k: v for k, v in self.names().items() if k.endswith("--json")}, {"notes add --json": "elsewhere", "notes find --json": "documented"})

    def test_two_declarations_of_one_name_need_two_descriptions(self):
        self.add_option('    add.add_argument("--tag", help="tag of the note")\n    find.add_argument("--tag", help="search for this tag")\n')
        self.edit("help/notes.md", "`--limit` defaults", "`--tag` limits the search.\n\n`--limit` defaults")
        self.assertEqual([x["name"] for x in self.watch(code=None)["undocumented"]], ["notes add --tag"])

    def test_an_example_shows_but_does_not_describe(self):
        self.add_option()
        self.edit("help/notes.md", '$ notes add "Buy milk"\n', '$ notes add "Buy milk"\n$ notes find --colour red\n')
        self.assertEqual(self.watch(code=0)["undocumented"], [])
        self.assertEqual(self.names()["notes find --colour"], "example")
        self.assertIn("2 only used in examples", self.cli("inventory", self.config))

    def test_impact_tells_it_and_records_nothing(self):
        self.add_option()
        self.assertEqual([x["name"] for x in self.result("impact", self.config, code=1)["undocumented"]], ["notes find --colour"])
        self.assertEqual([x["name"] for x in self.watch(code=1)["undocumented"]], ["notes find --colour"])

    def test_an_interrupted_watch_still_tells_it(self):
        self.add_option()
        with patch.object(auditing, "cancelled", lambda: True):
            self.cli("watch", self.config, "--full", code=130)
        self.assertEqual([x["name"] for x in self.watch(code=1)["undocumented"]], ["notes find --colour"])

    def test_freezing_a_baseline_does_not_swallow_the_news(self):
        self.add_option()
        with patch.object(auditing, "evaluate", side_effect=KeyboardInterrupt):
            self.cli("audit", self.config, code=130)
        self.cli("baseline", "freeze", self.config)
        self.assertEqual([x["name"] for x in self.watch(code=1)["undocumented"]], ["notes find --colour"])

    def test_no_change_writes_nothing(self):
        self.add_option()
        self.watch()

        def events() -> int:
            with Store.open(load_project(self.config).state, readonly=True) as store:
                return len(list(store.events()))
        before = events()
        self.watch()
        self.cli("inventory", self.config, code=1)
        self.assertEqual(events(), before)

    def test_a_program_that_disappears_leaves_no_gap(self):
        self.add_option()
        self.watch()
        (self.base / "product/notes.py").unlink()
        self.write("product/readme.txt", "nothing\n")
        self.assertEqual(self.watch(code=None)["standing"]["undocumented"], 0)


class ScopeTests(SurfaceCase):
    def internal(self, names: list[str], reason: str = "Only for the support team") -> None:
        self.configure(*self.SOURCES, rules=f'[[internal]]\nid = "support"\nnames = {json.dumps(names)}\nreason = "{reason}"\n')

    def test_an_internal_option_stays_out_with_its_reason(self):
        self.add_option()
        self.internal(["notes find --colour"])
        report = self.watch(code=0)
        self.assertEqual((report["undocumented"], report["standing"]["undocumented"]), ([], 0))
        row = next(x for x in self.result("inventory", self.config)["names"] if x["name"] == "notes find --colour")
        self.assertEqual((row["status"], row["reason"]), ("internal", "Only for the support team"))
        self.assertIn("internal: notes find --colour. Only for the support team", self.cli("inventory", self.config))
        self.configure(*self.SOURCES)  # The reason is withdrawn.
        self.assertEqual([x["name"] for x in self.watch(code=1)["undocumented"]], ["notes find --colour"])

    def test_a_reason_covers_only_what_it_names(self):
        self.add_option(NEW + '    find.add_argument("--colours", action="store_true", help="list the colours")\n')
        self.internal(["notes find --colour"])
        self.assertEqual([x["name"] for x in self.watch(code=1)["undocumented"]], ["notes find --colours"])
        for pattern, name, wanted in (("notes", "notes find --colour", True), ("notes find", "notes find --colour", True), ("notes fin", "notes find --colour", False),
                                      ("notes * --colour", "notes find --colour", True), ("notes * --colour", "notes find --colours", False), ("notes * --colour", "other find --colour", False),
                                      ("settings store", "settings store.path", True), ("settings store", "settings storage", False), ("note", "notes find", False)):
            with self.subTest(pattern=pattern, name=name):
                self.assertIs(covers(pattern, name), wanted)

    def test_a_name_that_no_longer_exists_is_told(self):
        self.internal(["notes find --colour", "notes find"])
        found = self.run_json("inventory", self.config, code=None)["diagnostics"]
        self.assertEqual([(x["reason"], x["detail"]) for x in found], [("names_nothing", "the product has no notes find --colour")])

    def test_a_reason_is_required(self):
        for text in ('id = "a"\nnames = ["x"]', 'id = "a"\nnames = ["x"]\nreason = " "', 'id = "a"\nnames = []\nreason = "x"', 'id = "a"\nnames = "x"\nreason = "x"'):
            with self.subTest(text):
                self.configure(*self.SOURCES, rules=f"[[internal]]\n{text}\n")
                self.cli("watch", self.config, code=2)
                self.assertRegex(self.stderr, r"internal\[0\]\.(names|reason)|missing internal\[0\]\.reason")

    def test_what_the_program_hides_is_no_gap(self):
        self.add_option('    find.add_argument("--probe", action="store_true", help=argparse.SUPPRESS)\n')
        self.assertEqual(self.watch(code=0)["undocumented"], [])
        self.assertEqual(self.names()["notes find --probe"], "hidden")

    def test_a_hidden_command_hides_its_options(self):
        self.add_option('    probe = commands.add_parser("probe", help=argparse.SUPPRESS)\n    probe.add_argument("--deep", action="store_true", help="look everywhere")\n')
        self.assertEqual(self.watch(code=0)["undocumented"], [])
        self.assertEqual({n: s for n, s in self.names().items() if "probe" in n}, {"notes probe": "hidden", "notes probe --deep": "hidden"})

    def test_a_program_that_is_too_large_is_told(self):
        with patch.object(flow, "STEPS", 40):
            report = self.run_json("inventory", self.config, code=3)["result"]
        self.assertIn("the program was not read to its end", [x["detail"] for x in report["catalogs"][0]["unread"]])

    def test_a_withdrawn_link_documents_nothing(self):
        claim, = [x["claim"] for x in self.result("statements", self.config)["statements"] if "20 notes" in x["text"]]
        self.assertEqual(self.names()["notes find --limit"], "documented")
        self.cli("review", "unlink", self.config, claim, "--reason", "it is about another limit", "--actor", "sam")
        self.assertEqual(self.names()["notes find --limit"], "undocumented")

    def test_the_first_watch_does_not_call_every_gap_new(self):
        self.add_option()
        other = self.config.with_name("other.toml")
        other.write_text(self.config.read_text(encoding="utf-8").replace("schema = 1", 'schema = 1\nstate = ".other"', 1), encoding="utf-8")
        for command in ("init", "snapshot", "extract"):
            self.cli(command, other)
        report = self.result("watch", other, code=None)
        self.assertEqual((report["undocumented"], report["standing"]["undocumented"]), ([], 1))

    def test_a_page_that_reveals_an_internal_option_is_told(self):
        self.internal(["notes find --limit"])
        self.assertIn("notes find --limit is internal, but 1 statement for readers describe it", self.cli("inventory", self.config))

    def test_what_cannot_be_read_is_no_complete_coverage(self):
        self.add_option("    from plugins import extend\n    extend(find)\n")
        report = self.run_json("inventory", self.config, code=3)
        self.assertEqual(report["completeness"], "partial")
        self.assertIn("notes find", [x["subject"] for x in report["result"]["catalogs"][0]["unread"]])
        self.assertEqual(self.watch(code=None)["standing"]["unread"], 1)
        self.cli("audit", self.config, code=3)

    def test_two_programs_with_one_name_are_not_counted(self):
        self.write("product/old/notes.py", PROGRAM)
        report = self.run_json("inventory", self.config, code=3)["result"]
        self.assertEqual([(x["name"], x["unread"][0]["detail"]) for x in report["catalogs"]], [("notes", "several files define a program of this name")])

    def test_status_filter(self):
        self.assertEqual(set(self.names(None, "--status", "example").values()), {"example"})
        self.cli("inventory", self.config, "--status", "good", code=2)


class LanguageTests(SurfaceCase):
    def prepare(self) -> None:
        self.write("help/ar/notes.md", "# notes add\n\nالقيمة الافتراضية للخيار `--days` هي 30 يوما.\n")

    def test_each_language_is_told_apart(self):
        report = self.result("inventory", self.config)
        self.assertEqual(report["catalogs"][0]["missing"], {"ar": ["notes find", "notes find --limit"]})
        self.assertIn("not in ar: 2  notes find, notes find --limit", self.cli("inventory", self.config))

    def test_a_statement_in_arabic_counts(self):
        self.add_option()
        self.write("help/ar/find.md", "# notes find\n\nيعرض الخيار `--colour` الملاحظات بهذا اللون فقط.\n")
        self.assertEqual(self.watch()["undocumented"], [])
        self.assertIn("notes find --colour", self.result("inventory", self.config)["catalogs"][0]["missing"]["en"])


REGISTRY = {"options": [{"name": "retention.days", "type": "int"}, {"name": "retention.archive", "type": "bool"}, {"name": "debug.dump", "type": "bool", "internal": True}]}


class RegistryTests(ProjectCase):
    PAGE = "# Settings\n\n`retention.days` defaults to 30 days.\n"

    def start(self, registry: str, page: str = PAGE, name: str = "options.json", content: str | None = None) -> dict[str, str]:
        self.write(f"product/{name}", content if content is not None else json.dumps(REGISTRY, indent=1))
        self.write("help/settings.md", page)
        self.configure(source_toml("help"), source_toml("product", role="behavior"), rules=f'[[registries]]\nid = "settings"\nsource = "product"\n{registry}')
        self.cli("init", self.config)
        return {x["name"]: x["status"] for x in self.result("inventory", self.config, code=None)["names"]}

    def test_names_of_a_list(self):
        found = self.start('path = "options.json"\nkey = "options"\n')
        self.assertEqual(found, {"settings retention.days": "documented", "settings retention.archive": "undocumented", "settings debug.dump": "hidden"})
        self.assertIn("settings retention.archive  entry  product/options.json:7", self.cli("inventory", self.config, code=1))

    def test_a_new_entry_is_detected(self):
        self.start('path = "options.json"\nkey = "options"\n')
        self.cli("audit", self.config, code=None)
        more = {"options": [*REGISTRY["options"], {"name": "retention.lock"}]}
        self.write("product/options.json", json.dumps(more, indent=1))
        self.assertEqual([x["name"] for x in self.result("watch", self.config, code=1)["undocumented"]], ["settings retention.lock"])

    def test_a_name_counts_only_as_a_whole_word(self):
        page = "# Settings\n\n`retention.days.max` is 90 days. The word retention.archived means something else.\n"
        self.assertEqual(self.start('path = "options.json"\nkey = "options"\n', page)["settings retention.days"], "undocumented")

    def test_navigation_and_plain_words_describe_nothing(self):
        page = "# Settings\n\n- [retention.archive](#archive)\n- [retention.days](#days)\n\n`retention.days` defaults to 30 days.\n\nSee `retention.archive` for more.\n"
        found = self.start('path = "options.json"\nkey = "options"\n', page)
        self.assertEqual((found["settings retention.archive"], found["settings retention.days"]), ("undocumented", "documented"))

    def test_a_heading_names_what_its_text_describes(self):
        page = "# Settings\n\n## `retention.archive`\n\nOld notes move to the archive.\n\n## `retention.days`\n"
        found = self.start('path = "options.json"\nkey = "options"\n', page)
        self.assertEqual((found["settings retention.archive"], found["settings retention.days"]), ("documented", "undocumented"))

    def test_keys_tables_and_symbols(self):
        self.assertEqual(self.start('path = "a.toml"\n', name="a.toml", content="[retention]\ndays = 30\narchive = true\n"),
                         {"settings retention.days": "documented", "settings retention.archive": "undocumented"})
        self.assertEqual(self.start('path = "b.toml"\nkey = "plans"\n', "# Plans\n\nThe plan basic has 3 seats.\n", "b.toml", "[plans.basic]\nseats = 3\n[plans.team]\nseats = 9\n"),
                         {"settings basic": "documented", "settings team": "undocumented"})
        self.assertEqual(self.start('path = "api.py"\nnames = "symbols"\n', "# API\n\n`export` writes 30 records.\n", "api.py", "def export():\n    pass\n\n\ndef load():\n    pass\n\n\ndef _inner():\n    pass\n"),
                         {"settings export": "documented", "settings load": "undocumented"})

    def test_a_registry_that_cannot_be_read_is_told(self):
        for text, said in (('path = "none.json"\n', "no file has this path"), ('path = "options.json"\nkey = "choices"\n', "it has no choices"), ('path = "options.json"\nkey = "options[name=retention.days]"\n', "")):
            with self.subTest(text):
                self.start(text)
                report = self.run_json("inventory", self.config, code=None)
                if said:
                    self.assertEqual((report["completeness"], report["result"]["catalogs"][0]["unread"][0]["detail"]), ("partial", said))
        self.start('path = "options.json"\nkey = "options"\n', content='{"options": [{"title": "x"}]}')
        self.assertIn("a row without name", self.cli("inventory", self.config, code=3))

    def test_wrong_settings_are_refused(self):
        for text, said in (('path = "../a"\n', "path"), ('path = "a"\nnames = "words"\n', "names expected one of"), ('path = "a"\nnames = "files"\nkey = "x"\n', "key only applies"), ('path = "a"\nkey = "["\n', "key invalid key")):
            with self.subTest(text):
                self.configure(source_toml("help"), source_toml("product", role="behavior"), rules=f'[[registries]]\nid = "settings"\nsource = "product"\n{text}')
                with self.assertRaisesRegex(InvalidInput, said):
                    load_project(self.config)
        self.configure(source_toml("help"), rules='[[registries]]\nid = "settings"\nsource = "none"\npath = "a"\n')
        with self.assertRaisesRegex(InvalidInput, "unknown source"):
            load_project(self.config)

    def test_nothing_to_look_into(self):
        self.write("help/a.md", "# A\n")
        self.write("product/a.txt", "a\n")
        self.configure(source_toml("product", role="behavior"))
        self.cli("inventory", self.config, code=2)
        self.assertIn("publication or translation", self.stderr)
        self.configure(source_toml("help"))
        self.cli("inventory", self.config, code=2)
        self.assertIn("role behavior", self.stderr)
        self.configure(source_toml("help"), source_toml("product", role="behavior"))
        self.cli("init", self.config)
        self.assertIn("No program and no registry was found", self.cli("inventory", self.config, code=3))

    def test_words(self):
        mentions = Mentions(Catalog("s", "registry", "a", [Public(f"s {n}", "entry", "a", 1) for n in ("--days", "a.b", "المدة", "Two words")]))
        for text, wanted in (("Use --days=3.", ["s --days"]), ("(a.b)", ["s a.b"]), ("a.b.c", []), ("Set a.b.", ["s a.b"]), ("«المدة»، ثم", ["s المدة"]), ("Two words here", ["s Two words"]), ("--days-old", [])):
            with self.subTest(text):
                self.assertEqual(sorted(mentions.of(text)), wanted)


POLICY = "# Retention policy\n\nThe default of `notes add --days` must be 60 days.\n\nThe default of `notes find --limit` must be 20 notes.\n\nStaff must report a loss within 2 days.\n"


class DutyTests(SurfaceCase):
    SOURCES = (*SurfaceCase.SOURCES, source_toml("policy", role="obligation", extra='approval = "approved"'))

    def prepare(self) -> None:
        self.write("policy/retention.md", POLICY)

    def duty(self) -> r.Finding:
        found = [f for f in self.findings() if f.owner == "product"]
        self.assertEqual(len(found), 1, found)
        return found[0]

    def test_the_product_owns_the_defect(self):
        found = self.duty()
        self.assertEqual((found.status, found.type, found.title), ("open", "contradiction", "The default of notes add --days must be 60 days."))
        self.assertIn("the default of --days is 30 days, not 60 days", found.actual)
        self.assertEqual([f.owner for f in self.findings()], ["product"])  # The guide is right about the product.

    def test_editing_the_guide_never_hides_it(self):
        for old, new in (("`--days` defaults to 30 days.", "`--days` defaults to 60 days."), ("`--days` defaults to 60 days.", "`--days` limits how long a note stays."), ("`--days` limits how long a note stays.\n\n", "")):
            self.edit("help/notes.md", old, new)
            self.assertEqual(self.watch(code=None)["standing"]["owners"]["product"], 1)
            self.assertEqual(self.duty().status, "open")

    def test_editing_the_policy_needs_a_person(self):
        self.edit("policy/retention.md", "must be 60 days", "must be 30 days")
        self.watch(code=None)
        found = self.duty()
        self.assertEqual(found.status, "open")
        self.assertIn("the product is the same", found.reason)
        decision, = found.decisions
        self.cli("review", "decide", self.config, decision, "--verdict", "supported", "--reason", "the board lifted the duty", "--actor", "sam")
        self.assertEqual(self.duty().status, "awaiting_verification")

    def test_removing_the_sentence_needs_a_person(self):
        self.edit("policy/retention.md", "The default of `notes add --days` must be 60 days.\n\n", "")
        self.watch(code=None)
        found = self.duty()
        self.assertEqual(found.status, "open")
        self.assertIn("was removed from the policy", found.reason)
        lost = [x for x in self.result("review", "list", self.config)["items"] if x["kind"] == "recheck"]
        self.cli("review", "remove", self.config, lost[0]["occurrence"], "--reason", "the board lifted the duty", "--actor", "sam")
        self.assertEqual(self.duty().status, "awaiting_verification")

    def test_the_policy_can_stop_naming_the_option(self):
        self.edit("policy/retention.md", "The default of `notes add --days` must be 60 days.", "Notes must be kept for 60 days.")
        self.watch(code=None)
        self.assertEqual(self.duty().status, "open")

    def test_a_change_of_the_product_settles_it(self):
        self.edit("product/notes.py", "default=30", "default=60")
        self.watch(code=None)
        self.assertEqual(self.duty().status, "awaiting_verification")
        self.edit("product/notes.py", "default=60", "default=45")
        self.watch(code=None)
        self.assertEqual(self.duty().status, "open")

    def test_a_policy_edit_and_later_the_product(self):
        self.edit("policy/retention.md", "must be 60 days", "must be 30 days")
        self.watch(code=None)
        self.edit("product/notes.py", "default=30", "default=14")
        self.watch(code=None)
        self.assertEqual((self.duty().status, "14 days" in self.duty().actual), ("open", True))
        self.edit("product/notes.py", "default=14", "default=30")
        self.watch(code=None)
        self.assertEqual(self.duty().status, "awaiting_verification")

    def test_a_duty_documents_nothing(self):
        """Readers of the guide do not see what the policy demands."""
        self.add_option()
        self.edit("policy/retention.md", "Staff must", "`notes find --colour` must show only notes of this colour.\n\nStaff must")
        self.assertEqual([x["name"] for x in self.watch(code=1)["undocumented"]], ["notes find --colour"])

    def test_a_symbol_of_the_code_can_be_linked(self):
        self.write("product/rules.py", "REPORT_DAYS = 3\n")
        self.watch(code=None)
        claim, = [x["claim"] for x in self.result("statements", self.config, "--source", "policy")["statements"] if "report a loss" in x["text"]]
        self.cli("review", "link", self.config, claim, "--source", "product", "--path", "rules.py", "--symbol", "REPORT_DAYS", "--reason", "the reminder uses it", "--actor", "sam")
        self.watch(code=None)
        found, = [f for f in self.findings() if "report a loss" in f.title]
        self.assertEqual((found.owner, found.status, "3" in found.actual), ("product", "open", True))
        self.edit("product/rules.py", "3", "2")
        self.watch(code=None)
        self.assertEqual([f.status for f in self.findings() if "report a loss" in f.title], ["awaiting_verification"])

    def test_duties_that_nobody_compared_are_counted(self):
        self.edit("policy/retention.md", "Staff must", "Reports are read by one person.\n\nStaff must")  # A fact is no duty.
        self.write("policy/next.md", "---\nstatus: draft\n---\n# Next policy\n\nStaff must report a fire within 1 hour.\n")  # A draft binds nobody.
        self.write("help/rules.md", "# Rules\n\nReaders must close the door behind them.\n")  # Only a policy demands something.
        text = self.cli("audit", self.config, code=None)
        self.assertRegex(text, r"duties not compared with the product +1\b")
        self.assertEqual(self.watch(code=None)["standing"]["unlinked"], 1)  # What the help demands is a statement without evidence.


RUN = {"name": "keeps_60_days", "method": "test", "outcome": "passed", "performed_at": "2027-06-30T10:00:00Z", "revision": "a1b2c3d4"}


class TestedDutyTests(SurfaceCase):
    SOURCES = (*SurfaceCase.SOURCES, source_toml("policy", role="obligation", extra='approval = "approved"'), source_toml("runs", role="measurement"))

    def prepare(self) -> None:
        self.write("policy/retention.md", "# Policy\n\nDeleted notes must be unreadable at once.\n\nA backup must be kept for at least 60 days.\n")
        self.record()

    def record(self, **changes) -> None:
        run = {k: v for k, v in {**RUN, **changes}.items() if v is not None}
        self.write("runs/tests.json", json.dumps({"format": "kazproof.receipts", "schema": 1, "receipts": [run]}))

    def link(self, text: str) -> str:
        claim, = [x["claim"] for x in self.result("statements", self.config, "--source", "policy")["statements"] if text in x["text"]]
        self.cli("review", "link", self.config, claim, "--source", "runs", "--path", "tests.json", "--run", "keeps_60_days", "--question", "measurement", "--reason", "the test covers it", "--actor", "sam")
        return claim

    def state(self) -> tuple[str, str]:
        self.watch(code=None)
        with Store.open(load_project(self.config).state, readonly=True) as store:
            found, = [d for d in store.heads("decision") if d.question == "measurement"]
        return found.verdict, found.reason

    def test_a_run_shows_whether_a_duty_is_met(self):
        self.link("Deleted notes")
        self.assertEqual(self.state()[0], "supported")
        self.record(outcome="failed")
        verdict, reason = self.state()
        self.assertEqual((verdict, "failed at revision a1b2c3d4" in reason), ("contradicted", True))
        found, = self.findings()
        self.assertEqual((found.owner, found.status), ("product", "open"))
        self.edit("help/notes.md", "`--days` defaults to 30 days.", "Deleted notes stay readable for a day.")
        self.assertEqual(self.state()[0], "contradicted")
        self.edit("policy/retention.md", "Deleted notes must be unreadable at once.", "Deleted notes must be unreadable soon.")
        self.assertEqual(self.state()[0], "contradicted")
        self.record(outcome="passed", performed_at="2027-07-01T10:00:00Z")
        self.assertEqual((self.state()[0], self.findings()[0].status), ("supported", "awaiting_verification"))

    def test_a_run_for_one_of_two_versions(self):
        self.link("Deleted notes")
        self.assertEqual(self.state()[0], "supported")
        text = self.config.read_text(encoding="utf-8")
        self.write("old/notes.py", "")
        self.config.write_text(text + source_toml("old", role="behavior", extra='scope = { version = "1" }'), encoding="utf-8")
        self.record(scope={"version": "2"})
        verdict, reason = self.state()
        self.assertEqual((verdict, "Not compared with version 1" in reason), ("partial", True), reason)
        self.record(scope={"version": ["1", "2"]})
        self.assertEqual(self.state()[0], "supported")

    def test_a_run_without_an_outcome_proves_nothing(self):
        self.link("Deleted notes")
        for changes in ({"outcome": "skipped"}, {"outcome": "error"}, {"revision": None}, {"performed_at": None}):
            with self.subTest(changes):
                self.record(**changes)
                verdict, reason = self.state()
                self.assertEqual(verdict, "insufficient")
        self.assertIn("needs performed_at", reason)

    def test_a_run_that_is_too_large_to_keep_decides_nothing(self):
        self.link("Deleted notes")
        self.record(outcome="failed", limitations=["x" * 25_000])
        verdict, reason = self.state()
        self.assertEqual((verdict, "too large to compare" in reason), ("insufficient", True))

    def test_a_run_does_not_show_a_number_that_it_does_not_record(self):
        self.link("A backup")
        self.assertEqual(self.state()[0], "insufficient")
        self.record(outcome="failed")
        self.assertEqual(self.state()[0], "contradicted")
        for value, wanted in ((60, "supported"), (30, "contradicted")):
            self.record(value=value, unit="days")
            self.assertEqual(self.state()[0], wanted)


@unittest.skipUnless(GIT, "needs git")
class RevisionTests(TestedDutyTests):
    """The product has a history, so a run tells which revision it tested."""

    SOURCES = (SurfaceCase.SOURCES[0], source_toml("product", kind="git", role="behavior"), *TestedDutyTests.SOURCES[2:])

    def prepare(self) -> None:
        super().prepare()
        self.first = self.commit("product")
        self.record()

    def record(self, **changes) -> None:
        super().record(**{**({"revision": self.first[:12]} if hasattr(self, "first") else {}), **changes})

    def test_a_run_shows_whether_a_duty_is_met(self):
        self.link("Deleted notes")
        self.assertEqual(self.state()[0], "supported")
        self.write("product/other.txt", "more\n")
        second = self.commit("product")
        self.assertIn("the product has another revision", " ".join(p["reason"] for x in self.result("impact", self.config, code=None)["direct"] for p in x["path"]))
        verdict, reason = self.state()
        self.assertEqual((verdict, "another revision" in reason), ("insufficient", True))
        self.record(outcome="failed")
        self.assertEqual(self.state()[0], "contradicted")  # A failure counts until a newer run passes.
        self.record(revision=second[:5])
        self.assertEqual(self.state()[0], "insufficient")  # So short that another revision could be meant.
        self.record(revision=second)
        self.assertEqual(self.state()[0], "supported")


if __name__ == "__main__":
    unittest.main()
