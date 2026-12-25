"""Sentences and commands of a page against the programs of the fixtures."""
from __future__ import annotations

from pathlib import Path
import sys
import tomllib
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests")]

from kazproof.compare.usage import judge, unit_of
from kazproof.evidence.stated import Glossary, passage_of, read_page
from kazproof.extract.documents import read
from support import programs


class LabelledSetTests(unittest.TestCase):
    """Differences that remain are listed, so that a change in either direction is noticed."""

    maxDiff = None

    def check(self, name: str, *known: str) -> None:
        missed, total = programs.differences(name)
        self.assertGreater(total, 50)
        self.assertEqual([next((k for k in known if m.startswith(k)), m) for m in missed], list(known))

    def test_first_set(self):
        self.check("programs.toml")

    def test_second_set(self):
        self.check("programs-check.toml",
                   "ferry trips find: By default the search covers six hours.: none instead of yes",
                   "ferry cache: `cache_minutes` in the settings file changes the default of `--minutes`.: open instead of yes")

    def test_third_set(self):
        self.check("programs-unseen.toml",
                   "records export: Pick the output with `--format`; only `csv` and `json` are available.: open instead of yes",
                   "records serve: The server listens on port 8080 unless `RECORDS_PORT` is set.: open instead of yes",
                   "records serve: `--timeout` defaults to half a minute.: open instead of yes",
                   "ferry trips find: Trips in the next 48 hours are the furthest `--within` can reach.: open instead of yes")

    def test_fourth_set(self):
        """A sentence names an option together with its command, as in `records export --days`."""
        data = tomllib.loads((ROOT / "tests/fixtures/programs-named.toml").read_text(encoding="utf-8"))
        self.assertEqual((programs.differences("programs-named.toml"), {x.get("lang") for x in data["sentence"]}), (([], 34), {None, "ar"}))

    def test_help_texts_with_a_denial_or_an_order(self):
        """Both sentences were contradicted wrongly on pages of this project."""
        def state(meaning: str, text: str) -> str:
            found = {"command": "notes tidy", "options": [], "meaning": meaning}
            page = read(f"# notes tidy\n\n{text}\n".encode(), "text/markdown", "a.md")
            claim = read_page(page, "en", Glossary(()), "notes").items[0].claim
            return judge(passage_of("a", claim, Glossary(()), source="", path=""), found).state
        for meaning, text, wanted in (
                ("confirm that a statement which is no longer found was removed on purpose", "`notes tidy` confirms the removal.", "unknown"),
                ("migrate the state format after a backup", "`notes tidy` saves the old database before it migrates.", "unknown"),
                ("delete notes after the backup", "`notes tidy` deletes notes before the backup.", "disagrees"),
                ("delete notes before the backup", "`notes tidy` deletes notes before the backup.", "unknown"),
                ("do not delete notes", "`notes tidy` deletes notes.", "disagrees"), ("delete notes", "`notes tidy` does not delete notes.", "disagrees"),
                ("delete notes that have no text", "`notes tidy` does not delete notes.", "unknown")):
            with self.subTest(meaning, text=text):
                self.assertEqual(state(meaning, text), wanted)

    def test_a_part_of_a_command_is_no_mistake(self):
        """Only a code sample promises that a command works as it stands."""
        known = programs.fixtures()
        for text, wanted in (("Write a week with `records export --days 7`.", "open"), ("Write a week with `records export --days seven`.", "no"),
                             ("`records purge --yes --dry-run` asks nothing.", "no"), ("```console\n$ records export --days 7\n```", "no")):
            with self.subTest(text):
                self.assertEqual(programs.sentence_state(programs.said(f"# Tips for records\n\n{text}\n", "en", known)), wanted)

    def test_tables_and_lists_of_options(self):
        """The first cell of a row names its subject, whatever the other cells mention."""
        known = programs.fixtures()
        for page, wanted in (
                ("# records export\n\n| Option | Default | Description |\n|---|---|---|\n| `--days` | 30 | Only records of the last days |\n| `--limit` | 500 | Largest number of rows |\n",
                 {("--days", "agrees"), ("--limit", "disagrees"), ("--limit", "agrees")}),
                ("# Commands of records\n\n| Command | Purpose |\n|---|---|\n| `export` | write records to a file |\n| `clean` | delete old records |\n", {("export", "agrees"), ("clean", "unknown")}),
                ("# Settings of records\n\n| Variable | Default |\n|---|---|\n| `RECORDS_DAYS` | 30 |\n| `RECORDS_PORT` | 9090 |\n", {("--days", "agrees"), ("--port", "disagrees")}),
                ("# records export\n\n- `--days`: only records of the last days (default: 30)\n- `--limit` - largest number of rows, 500 by default\n", {("--days", "agrees"), ("--limit", "disagrees")})):
            with self.subTest(page):
                self.assertEqual({(x[1].split(" ")[-1], x[2]) for x in programs.said(page, "en", known)}, wanted)

    def test_a_fixed_word_in_a_cell(self):
        """`Default: required` names no value. Each word is right for some options and wrong for others."""
        known, none = programs.fixtures(), "unknown"
        columns = {"en": {"default": "Default", "takes": "Type", "allowed": "Allowed values"}, "ar": {"default": "القيمة الافتراضية", "takes": "النوع", "allowed": "القيم المسموح بها"}}
        for about, name, column, words, wanted in (
                ("records purge", "--before", "default", ("required", "مطلوب"), "agrees"), ("records purge", "--before", "default", ("mandatory", "لازم"), "agrees"), ("records export", "--days", "default", ("mandatory", "لازم"), "disagrees"),
                ("records export", "--days", "default", ("Required", "إلزامي"), "disagrees"),
                ("records purge", "--before", "default", ("none", "لا يوجد"), "agrees"),
                ("records export", "--limit", "default", ("none", "لا يوجد"), "disagrees"), ("records export", "--limit", "default", ("not set", "غير محددة"), "disagrees"),
                ("records export", "--state-dir", "default", ("not set", "غير محدد"), "agrees"), ("records export", "--compress", "default", ("off", "معطّل"), "agrees"), ("records export", "--compress", "default", ("on", "مُفعَّل"), "disagrees"),
                ("records export", "--days", "takes", ("integer", "عدد صحيح"), "agrees"), ("records export", "--days", "takes", ("text", "نص"), "disagrees"), ("records export", "--days", "takes", ("flag", "بدون قيمة"), "disagrees"),
                ("records serve", "--timeout", "takes", ("number", "رقم"), "agrees"), ("records serve", "--timeout", "takes", ("int", "رقم صحيح"), "disagrees"),
                ("records export", "--compress", "takes", ("switch", "مفتاح"), "agrees"), ("records export", "--compress", "takes", ("string", "نص"), "disagrees"), ("records export", "--days", "takes", ("integer, may be repeated", "عدد صحيح، يمكن تكراره"), "disagrees"),
                ("records export", "--format", "takes", ("number", "عدد"), none), ("records export", "--format", "allowed", ("any", "أي قيمة"), "disagrees"), ("records export", "--limit", "allowed", ("any value", "أي قيمة"), "disagrees"),
                ("records purge", "--keep", "allowed", ("any", "أي قيمة"), "agrees"), ("records export", "--limit", "allowed", ("at most 5000", "5000 على الأكثر"), "agrees"), ("records export", "--limit", "allowed", ("at most 800", "800 على الأكثر"), "disagrees"),
                ("records export", "--format", "allowed", ("`csv`, `json`", "`csv`، `json`"), "agrees"), ("records export", "--format", "allowed", ("`csv`, `xml`", "`csv`، `xml`"), "disagrees"),
                ("records export", "--limit", "allowed", ("none", "لا يوجد"), none), ("records export", "--limit", "takes", ("rows", "صفوف"), none)):
            for tag, word in zip(columns, words):
                with self.subTest(option=name, column=column, word=word):
                    page = f"# {about}\n\n| Option | {columns[tag][column]} |\n|---|---|\n| `{name}` | {word} |\n"
                    self.assertEqual({(x[1].split(" ")[-1], x[2]) for x in programs.said(page, tag, known)}, {(name, wanted)})

    def test_what_an_unknown_part_of_a_program_does_with_a_missing_value(self):
        """The command line says that nothing is set. Whether the program then takes a value of its own is not known."""
        code = "import argparse\nfrom elsewhere import run\nparser = argparse.ArgumentParser(prog='tool')\nparser.add_argument('--days', type=int)\nargs = parser.parse_args()\n"
        page = "| Option | Default |\n|---|---|\n| `tool --days` | {} |\n"
        for ending, word, wanted in (("run(args)\n", "none", "unknown"), ("run(args)\n", "not set", "agrees"), ("print(args.days)\n", "none", "agrees")):
            with self.subTest(ending, word=word):
                self.assertEqual([x[2] for x in programs.said(page.format(word), "en", [programs.faces({"tool.py": code + ending})])], [wanted])

    def test_a_changed_program_changes_every_answer(self):
        """The same labels against programs with other values: agreement must not survive."""
        known = programs.fixtures()
        files = programs.source(programs.FOLDER / "records")
        files["product/store/settings.toml"] = "[retention]\ndays = 14\n"
        files["product/store/defaults.py"] = files["product/store/defaults.py"].replace("1000", "500").replace('("csv", "json")', '("csv", "json", "xml")')
        files["product/cli.py"] = files["product/cli.py"].replace("> 5000", "> 800").replace('"--before", required=True', '"--before"').replace("keep = 14 if", "keep = 7 if")
        other = [programs.faces(files), *known[1:]]
        for about, text, before, after in (
                ("records export", "`--days` defaults to 30 days.", "yes", "no"), ("records export", "`--days` defaults to 14 days.", "no", "yes"),
                ("records export", "`--limit` defaults to 1000.", "yes", "no"), ("records export", "`--limit` is at most 5000.", "yes", "no"),
                ("records export", "`--format` accepts only `csv` and `json`.", "yes", "no"), ("records purge", "`--before` is required.", "yes", "no"),
                ("records clean", "`--keep-days` defaults to 14 days for the `basic` plan.", "yes", "no")):
            with self.subTest(text):
                page = f"# {about}\n\n{text}\n"
                self.assertEqual([programs.sentence_state(programs.said(page, "en", k)) for k in (known, other)], [before, after])


class SentenceTests(unittest.TestCase):
    """One property of one option at a time, each with the sentence that has to fail."""

    def state(self, text: str, tag: str = "en", **option) -> tuple[str, str]:
        page = read_page(read((f"{text}\n").encode(), "text/markdown", "a.md"), tag, Glossary(()), "p")
        passage = passage_of("claim:c", page.items[0].claim, Glossary(()), source="", path="")
        found = judge(passage, {"name": "--days", "command": "tool", "takes": "int", "effect": "read", **option})
        return found.state, found.reason

    def test_the_name_alone_proves_nothing(self):
        for text in ("`--days` exists.", "Use `--days` for good results.", "`--days` sorts the output by name."):
            with self.subTest(text):
                self.assertEqual(self.state(text, meaning="days to keep files", default=[{"value": 3}])[0], "unknown")

    def test_an_empty_list_is_no_default(self):
        """The parser needs it to collect values. Whoever writes `none` is right, and what the code does then is not known."""
        for text, language, default, expected in (
                ("| Option | Default |\n| --- | --- |\n| `--days` | none |", "en", [{"value": []}], "agrees"), ("| الخيار | الافتراضي |\n| --- | --- |\n| `--days` | لا شيء |", "ar", [{"value": []}], "agrees"),
                ("| Option | Default |\n| --- | --- |\n| `--days` | none |", "en", [{"value": ["a"]}], "disagrees"), ("`--days` defaults to `a`.", "en", [{"value": []}], "unknown"),
                ("`--days` defaults to `a`.", "en", [{"value": "b"}], "disagrees"), ("| Option | Default |\n| --- | --- |\n| `--days` | none |", "en", [{"value": [], "when": "--all"}, {"value": ["a"]}], "disagrees")):
            with self.subTest(text, default=default):
                self.assertEqual(self.state(text, language, takes="text", default=default)[0], expected)

    def test_words_that_are_no_default(self):
        for text, language, expected in (("The default of `--days` is xml.", "en", "disagrees"), ("The default of `--days` is xml format.", "en", "disagrees"), ("The default of `--days` is xml if nothing is given.", "en", "disagrees"), ("The default of `--days` is csv.", "en", "agrees"),
                                         ("The default for the option `--days` is csv.", "en", "agrees"), ("The default value of `--days` is json.", "en", "disagrees"), ("القيمة الافتراضية للخيار `--days` هي csv.", "ar", "agrees"), ("القيمة الافتراضية للخيار `--days` هي json.", "ar", "disagrees"),
                                         ("The default of `--days` is taken from the profile.", "en", "unknown"), ("القيمة الافتراضية للخيار `--days` هي xml.", "ar", "disagrees"), ("القيمة الافتراضية للخيار `--days` هي مأخوذة من الملف.", "ar", "unknown")):
            with self.subTest(text):
                self.assertEqual(self.state(text, language, takes="text", choices=["csv", "json"], default=[{"value": "csv"}])[0], expected)

    def test_the_words_of_the_program(self):
        """A page that repeats the description is right, whatever its words are."""
        help_ = "judge: look at the evidence. classify: say what a sentence is that no rule recognized"
        table = "| Option | Meaning |\n| --- | --- |\n| `--days` | {} |\n"
        for text, expected in ((help_, "agrees"), (help_.capitalize() + ".", "agrees"), ("classify: say what a sentence is that no rule recognized", "agrees"), ("classify: say what a sentence is that a rule recognized", "unknown")):
            with self.subTest(text):
                self.assertEqual(self.state(table.format(text), takes="text", meaning=help_, effect="read")[0], expected)

    def test_the_words_of_the_program_with_a_name_in_them(self):
        """A name such as `no_claim` in the description is blanked for other questions, and the page still repeats every word."""
        help_ = "what the evidence says about the statement. no_claim: nothing in it can be right or wrong"
        table = "| Option | Meaning |\n| --- | --- |\n| `--days` | {} |\n"
        for text, expected in ((help_.capitalize() + ".", "agrees"), (help_.capitalize().replace("no_claim: nothing", "no_claim: something"), "unknown")):
            with self.subTest(text):
                self.assertEqual(self.state(table.format(text), takes="text", meaning=help_, effect="read")[0], expected)

    def test_half_of_a_sentence_of_the_program(self):
        """`It needs nothing and only looks` is read as two statements, and each of them repeats the program."""
        help_ = "the plan file. This command needs nothing from it and only looks whether it fits, so that all commands can have it"
        table = "| Option | Meaning |\n| --- | --- |\n| `--days` | {} |\n"
        for text, expected in (("This command needs nothing from it.", "agrees"), ("This command needs nothing from it and only looks whether it fits, so that all commands can have it.", "agrees"), ("This command needs much from it.", "unknown")):
            with self.subTest(text):
                self.assertEqual(self.state(table.format(text), takes="text", meaning=help_, effect="read")[0], expected)

    def test_a_description_that_denies_only_one_of_two_things(self):
        help_ = "show it to reviewers, but do not decide with it"
        for text, expected in (("`--days` shows it to reviewers.", "agrees"), ("`--days` does not show it to reviewers.", "disagrees"), ("`--days` decides with it.", "disagrees"), ("`--days` does not decide with it.", "agrees"),
                               ("| Option | Meaning |\n| --- | --- |\n| `--days` | Show it to reviewers, but do not decide with it |", "agrees")):
            with self.subTest(text):
                self.assertEqual(self.state(text, takes="flag", meaning=help_, effect="read")[0], expected)

    def test_a_default_under_a_condition(self):
        rows = [{"value": 14, "when": "--plan is basic", "if": [["--plan", "eq", "basic"]], "from": None}, {"value": 90, "when": "--plan is not basic", "if": [["--plan", "ne", "basic"]], "from": None}]
        option = {"default": rows, "related": {"--plan": ["basic", "team"]}}
        for text, expected in (("`--days` defaults to 14 days.", "disagrees"), ("`--days` defaults to 90 days for `team`.", "agrees"), ("`--days` defaults to 14 days for `team`.", "disagrees"),
                               ("`--days` defaults to 14 days for `basic` and 90 days for `team`.", "agrees"), ("`--days` defaults to 90 days for `basic` and 14 days for `team`.", "disagrees")):
            with self.subTest(text):
                self.assertEqual(self.state(text, **option)[0], expected)
        self.assertIn("only one of the defaults", self.state("`--days` defaults to 14 days.", **option)[1])

    def test_units(self):
        option = {"default": [{"value": 2}], "meaning": "days to keep files"}
        for text, expected in (("`--days` defaults to 48 hours.", "agrees"), ("`--days` defaults to 2 hours.", "disagrees"), ("`--days` is a number of hours.", "disagrees"), ("`--days` is a number of days.", "agrees"),
                               ("`--days` defaults to 2.", "agrees"), ("`--days` defaults to 2 files.", "unknown")):
            with self.subTest(text):
                self.assertEqual(self.state(text, **option)[0], expected)

    def test_limits(self):
        for text, expected in (("`--days` is at most 90.", "agrees"), ("`--days` is at most 30.", "disagrees"), ("`--days` is less than 91.", "agrees"), ("`--days` is less than 90.", "disagrees"),
                               ("`--days` must be between 1 and 90.", "agrees"), ("`--days` must be between 0 and 90.", "disagrees"), ("The maximum of `--days` is 30.", "disagrees")):
            with self.subTest(text):
                self.assertEqual(self.state(text, least=1, most=90)[0], expected)
        self.assertEqual(self.state("`--days` is at most 90.")[0], "unknown")
        self.assertEqual(self.state("Without `--days`, at most 7 days are kept.", most=90, default=[{"value": 7}], meaning="days to keep")[0], "agrees")

    def test_a_second_request_is_no_time(self):
        for meaning, wanted in (("most pages of this run. A page can need a second request", None), ("each second request is counted", "request"), ("how long to wait, in seconds", "second"), ("the pause of a second between two requests", "second"),
                                ("limit for every second of the run", "second")):
            with self.subTest(meaning):
                self.assertEqual(unit_of({"name": "--limit", "takes": "int", "meaning": meaning}), wanted)

    def test_an_absent_option(self):
        absent = {"absent": True, "similar": "--day"}
        self.assertEqual(self.state("`--days` filters by age.", **absent)[0], "disagrees")
        self.assertEqual(self.state("There is no option `--days`.", **absent)[0], "unknown")
        self.assertEqual(self.state("`--days` was removed in version 3.", **absent)[0], "unknown")

    def test_a_flag(self):
        flag = {"name": "--night", "names": ["--night"], "off": ["--no-night"], "takes": "flag", "default": [{"value": False}], "meaning": "include night trips"}
        for text, expected in (("`--night` is on by default.", "disagrees"), ("`--night` is off by default.", "agrees"), ("`--night` is disabled by default.", "agrees"), ("`--night` needs a date.", "disagrees"),
                               ("`--night` includes night trips.", "agrees"), ("`--night` excludes night trips.", "disagrees"), ("`--night` does not include night trips.", "disagrees")):
            with self.subTest(text):
                self.assertEqual(self.state(text, **flag)[0], expected)

    def test_an_option_that_nothing_reads(self):
        self.assertEqual(self.state("`--days` keeps files for some days.", meaning="days to keep files", effect="none found")[0], "unknown")

    def test_order_and_other_names(self):
        option = {"order": ["--days", "TOOL_DAYS", "days"], "names": ["--days", "-d"], "default": [{"value": 3}]}
        for text, expected in (("`--days` overrides `TOOL_DAYS`.", "agrees"), ("`TOOL_DAYS` overrides `--days`.", "disagrees"), ("`--days` is overridden by `TOOL_DAYS`.", "disagrees"), ("`-d` is short for `--days`.", "agrees"),
                               ("`-x` is short for `--days`.", "disagrees")):
            with self.subTest(text):
                self.assertEqual(self.state(text, **option)[0], expected)

    def test_a_condition_in_an_earlier_sentence(self):
        """`Then` points back to something that the parser does not know. It cannot refute such a sentence, as with `if` in the same one."""
        for language, text in (("en", "Such commands then need `--days`."), ("en", "In that case `--days` is required."), ("en", "Otherwise `--days` is required."), ("en", "`--days` is required if you export."),
                               ("ar", "عندئذ يكون الخيار `--days` مطلوبًا."), ("ar", "في هذه الحالة الخيار `--days` مطلوب."), ("ar", "وإلا فالخيار `--days` مطلوب.")):
            with self.subTest(text):
                self.assertEqual(self.state(text, language, required=False), ("unknown", "--days is optional for the parser, the condition has to be read"))
                self.assertRegex(self.state(text, language, required=True)[1], "^--days is required")
        for language, text in (("en", "Such commands need `--days`."), ("ar", "الخيار `--days` مطلوب لذلك."), ("ar", "يكون الخيار `--days` مطلوبًا.")):
            with self.subTest(text):
                self.assertEqual(self.state(text, language, required=False), ("disagrees", "--days is optional"))
        self.assertEqual(self.state("يكون الخيار `--days` اختياريًا.", "ar", required=True)[0], "disagrees")

    def test_arabic(self):
        for text, option, expected in (
                ("القيمة الافتراضية للخيار `--days` هي 30 يوما.", {"default": [{"value": 30}]}, "agrees"), ("القيمة الافتراضية للخيار `--days` هي ٣٠ يوما.", {"default": [{"value": 14}]}, "disagrees"),
                ("الخيار `--days` مطلوب.", {"required": True}, "agrees"), ("`--days` هو الخيار المطلوب.", {"required": False}, "disagrees"), ("`--days` هو عدد الأيام المطلوبة.", {"required": False}, "agrees"), ("الخيار `--days` غير مطلوب.", {"required": True}, "disagrees"), ("الخيار `--days` لا يزيد عن 9 أيام.", {"most": 9}, "agrees"),
                ("الخيار `--days` لا يزيد عن 9 أيام.", {"most": 5}, "disagrees"), ("`--days` هو عدد الساعات.", {"meaning": "days to keep files"}, "disagrees"),
                ("لا يمكن استخدام `--days` مع `--all`.", {"excludes": ["--all"]}, "agrees"), ("استخدم `--days` مع `--all`.", {"excludes": ["--all"]}, "disagrees")):
            with self.subTest(text):
                self.assertEqual(self.state(text, "ar", **option)[0], expected)


class PageTests(unittest.TestCase):
    """Which option of which command a sentence is about."""

    def keys(self, text: str) -> list[tuple[str, str]]:
        return [(row[1], row[2]) for row in programs.said(text, "en", programs.fixtures())]

    def test_the_heading_names_the_command(self):
        self.assertEqual(self.keys("# records export\n\n`--days` defaults to 30 days.\n"), [("records export --days", "agrees")])
        self.assertEqual(self.keys("# records serve\n\n`--plan` defaults to `basic`.\n\n# records clean\n\n`--plan` defaults to `team`.\n"), [("records serve --plan", "agrees"), ("records clean --plan", "disagrees")])

    def test_a_value_with_the_name_of_a_command(self):
        """`export` is a command of this program, and here it is a value."""
        code = ("import argparse\nparser = argparse.ArgumentParser(prog='tool')\ncommands = parser.add_subparsers()\nexport = commands.add_parser('export')\nexport.add_argument('--rows', type=int, default=5)\n"
                "show = commands.add_parser('show')\nshow.add_argument('--kind', choices=['export', 'plan'], default='plan')\nprint(parser.parse_args())\n")
        def keys(text: str) -> list[tuple[str, str]]:
            return [(row[1], row[2]) for row in programs.said(text, "en", [programs.faces({"tool.py": code})])]
        head = "# tool show\n\n"
        self.assertEqual(keys(head + "`--kind` accepts `export` and `plan`.\n"), [("tool show --kind", "agrees")])
        self.assertEqual(keys(head + "| Option | Meaning |\n| --- | --- |\n| `--kind` | Allowed: `export`, `plan` |\n"), [("tool show --kind", "agrees")])
        self.assertEqual(keys(head + "`export` writes at most `--rows` rows. Without `--rows` it writes 5 rows.\n")[0][0], "tool export --rows")
        self.assertEqual(keys("# tool\n\n`export` accepts `--kind`.\n"), [("tool export --kind", "disagrees")])

    def test_a_row_about_an_argument(self):
        table = "# records export\n\n| Argument | Meaning | Default |\n| --- | --- | --- |\n| {} | {} | {} |\n"
        for name in ("`TARGET`", "`<target>`", "TARGET"):
            with self.subTest(name):
                self.assertEqual(self.keys(table.format(name, "File to write", "required")), [("records export <target>", "agrees")] * 2)
        self.assertEqual(self.keys(table.format("`TARGET`", "File to write", "`a.txt`"))[1], ("records export <target>", "disagrees"))
        self.assertEqual([k for k, _ in self.keys(table.format("`OTHER`", "File to write", "required"))], [])

    def test_a_row_that_mentions_another_command(self):
        """The heading names the command of the option in the first cell. Without one, the row may name it."""
        known = programs.fixtures()
        for tag, head, words in (("en", "What it does", "At most 1000 rows, as many as `records purge` removes"), ("ar", "ما يفعله", "لا أكثر من 1000 صف، بقدر ما يحذفه `records purge`")):
            for title, wanted in (("records export", {("records export --limit")}), ("Rows", {"records purge --limit"})):
                with self.subTest(title, language=tag):
                    page = f"# {title}\n\n| Option | {head} |\n|---|---|\n| `--limit` | {words} |\n"
                    self.assertEqual({x[1] for x in programs.said(page, tag, known)}, wanted)

    def test_a_section_about_something_else(self):
        found = self.keys("# records export\n\n`--limit` defaults to 1000.\n\n## Other tools\n\n`--color` is common.\n")
        self.assertEqual([s for _, s in found], ["agrees", "unknown"])

    def test_a_page_without_the_program_is_left_alone(self):
        self.assertEqual(self.keys("# Cooking\n\n`--days` defaults to 30 days.\n\nBring 3 eggs.\n"), [])

    def test_the_next_sentence_speaks_of_the_same_option(self):
        found = self.keys("# records export\n\n`--limit` sets the largest number of rows. By default it is 500.\n")
        self.assertEqual(found[-1], ("records export --limit", "disagrees"))
        between = self.keys("# records export\n\n`--limit` sets the largest number of rows. Reports are shared with the team. By default it is 500.\n")
        self.assertNotIn(("records export --limit", "disagrees"), between)


if __name__ == "__main__":
    unittest.main()
