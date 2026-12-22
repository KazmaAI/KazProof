"""Sentences and commands of a page against the programs of the fixtures."""
from __future__ import annotations

from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests")]

from kazproof.compare.usage import judge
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

    def test_arabic(self):
        for text, option, expected in (
                ("القيمة الافتراضية للخيار `--days` هي 30 يوما.", {"default": [{"value": 30}]}, "agrees"), ("القيمة الافتراضية للخيار `--days` هي ٣٠ يوما.", {"default": [{"value": 14}]}, "disagrees"),
                ("الخيار `--days` مطلوب.", {"required": True}, "agrees"), ("الخيار `--days` غير مطلوب.", {"required": True}, "disagrees"), ("الخيار `--days` لا يزيد عن 9 أيام.", {"most": 9}, "agrees"),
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
