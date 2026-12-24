"""Command lines read from code without running it, compared with the parsers that the same code builds."""
from __future__ import annotations

from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests")]

import kazproof.interfaces.cli as own
from kazproof.extract.commands import check, examples, lines, program_of
from support import programs
from support.views import view

PARSER = "import argparse\nparser = argparse.ArgumentParser(prog='tool')\n"


def read(code: str, **files: str) -> programs.Interface:
    return programs.faces({"tool.py": code, **{k.replace("__", "/") + ".py": v for k, v in files.items()}})


def observed(code: str, key: str, **files: str) -> dict:
    found = read(code, **files).describe(key)
    assert found.status == "resolved", found
    return dict(found.observed)


class RealParserTests(unittest.TestCase):
    """The parser itself is the reference. Labels of a person could share a misunderstanding with the code."""

    def test_own_command_line(self):
        parser = programs.captured(lambda: own.main(["doctor", "."]))
        real = programs.built(parser)
        face = programs.faces(programs.source(ROOT / "src"))
        self.assertGreater(sum(map(len, real.values())), 200)
        self.assertEqual(programs.static(face.programs[0]), real)
        totals, unlike = programs.attempts(parser, face.programs[0], 1500, 11, own.parse)
        self.assertGreater(totals["accepted, accepted"], 300)
        self.assertGreater(totals["refused, refused"], 300)
        self.assertEqual([x for x in unlike if "refused by the parser" in x], [])
        self.assertLess(len(unlike), 15)

    def test_fixture_programs(self):
        for name, folder, module, function in (("records", "records/product", "cli", "build"), ("ferry", "ferry/src", "ferry.main", "parser")):
            with self.subTest(name):
                parser = programs.fixture_parser(programs.FOLDER / folder, module, function)
                program = programs.faces(programs.source(programs.FOLDER / name)).programs[0]
                self.assertEqual(programs.static(program), programs.built(parser))
                totals, unlike = programs.attempts(parser, program, 1500, 7)
                self.assertGreater(min(totals["accepted, accepted"], totals["refused, refused"]), 200)
                # What the parser hides behind --help is wrong for a reader, too.
                self.assertEqual([x for x in unlike if "refused by the parser" in x or not any(w in x for w in (" -h", " --h", " --v"))], [])


class DefaultTests(unittest.TestCase):
    def test_a_default_behind_the_parser(self):
        code = PARSER + "parser.add_argument('--days', type=int)\nargs = parser.parse_args()\ndays = args.days if args.days is not None else 30\nprint(days)\n"
        self.assertEqual(observed(code, "tool --days")["default"], [{"value": 30}])

    def test_order_of_variable_file_and_built_in_value(self):
        code = ("import argparse, json, os\nDEFAULTS = {'days': 30, 'rows': 5}\ndef load(path):\n    values = dict(DEFAULTS)\n    if os.path.exists(path):\n"
                "        with open(path) as file:\n            values.update(json.load(file))\n    return values\n"
                "def main():\n    parser = argparse.ArgumentParser(prog='tool')\n    parser.add_argument('--days', type=int)\n    args = parser.parse_args()\n"
                "    settings = load('team.json')\n    days = args.days or os.environ.get('TOOL_DAYS') or settings['days']\n    print(int(days))\nmain()\n")
        found = observed(code, "tool --days")
        self.assertEqual(found["order"], ["--days", "TOOL_DAYS", "days"])
        self.assertEqual([(x["value"]) for x in found["default"]], [30])
        self.assertEqual(observed(code.replace("'days': 30", "'days': 14"), "tool --days")["default"], [{"value": 14}])

    def test_a_default_can_depend_on_another_option(self):
        found = observed((programs.FOLDER / "records/product/cli.py").read_text(encoding="utf-8").replace("from store.config import load\n", "").replace(
            "from store.defaults import FORMATS, MAX_ROWS, days_for\n", "FORMATS, MAX_ROWS, days_for = ('csv',), 10, len\n"), "records clean --keep-days")
        self.assertEqual([(x["value"], x["if"]) for x in found["default"]], [(14, [["--plan", "eq", "basic"]]), (90, [["--plan", "ne", "basic"]])])

    def test_what_only_a_run_shows_stays_open(self):
        """A table that other code fills, a value from the clock and a changed module name are never reported as facts."""
        for name, code in {
                "handed over": PARSER + "import plugins\nKINDS = ['a']\nplugins.extend(KINDS)\nparser.add_argument('--kind', choices=KINDS)\nparser.parse_args()\n",
                "computed": PARSER + "import plugins\nparser.add_argument('--kind', choices=plugins.names())\nparser.parse_args()\n"}.items():
            with self.subTest(name):
                self.assertNotIn("choices", observed(code, "tool --kind"))
        changed = ("import argparse\nLIMIT = 5\ndef set_limit(value):\n    global LIMIT\n    LIMIT = value\ndef main():\n    parser = argparse.ArgumentParser(prog='tool')\n"
                   "    parser.add_argument('--rows', type=int, default=LIMIT)\n    parser.parse_args()\nif __name__ == '__main__':\n    set_limit(7)\n    main()\n")
        self.assertEqual(observed(changed, "tool --rows")["default"], [{"value": 7}])
        self.assertEqual(observed(changed.replace("    global LIMIT\n", ""), "tool --rows")["default"], [{"value": 5}])
        self.assertNotIn("default", observed(changed.replace("set_limit(7)", "import plugins\n    set_limit(plugins.rows())"), "tool --rows"))
        # Started by a script of the package, where other modules can call the function first.
        script = {"pyproject.toml": "[project]\nname = 'tool'\n[project.scripts]\ntool = 'tool:main'\n"}
        self.assertNotIn("default", programs.faces({**script, "tool.py": changed.rpartition("if __name__")[0]}).describe("tool --rows").observed)
        filled = ("import argparse\nKINDS = ['a']\ndef add(kind):\n    KINDS.append(kind)\ndef main():\n    parser = argparse.ArgumentParser(prog='tool')\n"
                  "    parser.add_argument('--kind', choices=KINDS)\n    parser.parse_args()\n")
        self.assertNotIn("choices", programs.faces({**script, "tool.py": filled}).describe("tool --kind").observed)
        self.assertEqual(programs.faces({**script, "tool.py": filled.replace("KINDS.append(kind)", "return kind")}).describe("tool --kind").observed["choices"], ["a"])
        clock = PARSER + "import time\nparser.add_argument('--rows', type=int, default=time.time())\nparser.parse_args()\n"
        self.assertTrue(observed(clock, "tool --rows")["open"])

    def test_limits_from_the_code_that_refuses(self):
        for name, body in {
                "after parsing": "parser.add_argument('--rows', type=int, default=5)\nargs = parser.parse_args()\nif args.rows > 9 or args.rows < 2:\n    parser.error('rows')\n",
                "converter": "def rows(text):\n    value = int(text)\n    if not 2 <= value <= 9:\n        raise argparse.ArgumentTypeError('rows')\n    return value\n"
                             "parser.add_argument('--rows', type=rows, default=5)\nparser.parse_args()\n"}.items():
            with self.subTest(name):
                found = observed(PARSER + body, "tool --rows")
                self.assertEqual((found["least"], found["most"]), (2, 9))
        both = "parser.add_argument('--rows', type=int)\nparser.add_argument('--fast', action='store_true')\nargs = parser.parse_args()\nif args.fast and args.rows > 9:\n    parser.error('rows')\n"
        self.assertNotIn("most", observed(PARSER + both, "tool --rows"))  # Only a limit for fast runs.

    def test_a_limit_behind_the_choice_of_a_command(self):
        """The condition that selects the command holds whenever it runs. The same option of another command has its own limit."""
        head = ("sub = parser.add_subparsers(dest='command')\n"
                "for name in ('one', 'two'):\n    sub.add_parser(name).add_argument('--days', type=int)\nargs = parser.parse_args()\n").replace(
                "for name in ('one', 'two'):\n    sub.add_parser(name)", "one = sub.add_parser('one', aliases=['first'])\none.add_argument('--days', type=int)\none.add_argument('--fast', action='store_true')\nsub.add_parser('two')")
        nested = "if args.command == 'one':\n    if args.days > 365:\n        parser.error('too many')\nelif args.command == 'two':\n    if args.days > 9:\n        parser.error('too many')\n    print(args.days)\n"
        for name, tail, one, two in (("nested", nested, 365, 9), ("together", "if args.command == 'one' and args.days > 365:\n    parser.error('too many')\nprint(args.days)\n", 365, None),
                                     ("several names", nested.replace("== 'one'", "in ('one', 'first')"), 365, 9), ("not the other", nested.replace("== 'one'", "!= 'two'"), 365, 9),
                                     ("several names, one limit", "if args.command in ('one', 'first') and args.days > 365:\n    parser.error('too many')\nprint(args.days)\n", 365, None),
                                     ("for both", "if args.days > 30:\n    parser.error('too many')\n", 30, 30), ("only sometimes", nested.replace("args.days > 365", "args.days > 365 and args.fast"), None, 9)):
            with self.subTest(name):
                self.assertEqual([observed(PARSER + head + tail, f"tool {c} --days").get("most") for c in ("one", "two")], [one, two])
                known = read(PARSER + head + tail).programs
                calls = [lines(f"tool {c} --days 400")[0] for c in ("one", "two")]
                self.assertEqual([check(line, *program_of(line, known)).state for line in calls], ["refused" if most else "accepted" for most in (one, two)])

    def test_an_option_without_effect(self):
        code = PARSER + "parser.add_argument('--old', help='does nothing')\nparser.add_argument('--new')\nargs = parser.parse_args()\nprint(args.new)\n"
        self.assertEqual([observed(code, f"tool --{n}")["effect"] for n in ("old", "new")], ["none found", "read"])
        self.assertEqual(observed(code.replace("print(args.new)", "import plugins\nplugins.run(args)"), "tool --old")["effect"], "unknown")


class ProgramTests(unittest.TestCase):
    def test_all_libraries(self):
        faces = programs.fixtures()
        self.assertEqual([p.root.name for f in faces for p in f.programs], ["records", "greet", "parcels", "ferry"])

    def test_an_unknown_part_makes_missing_options_uncertain(self):
        code = PARSER + "import plugins\nplugins.add_options(parser)\nparser.add_argument('--days')\nparser.parse_args()\n"
        self.assertEqual(read(code).describe("tool --other").status, "missing")
        self.assertEqual(read(code.replace("plugins.add_options(parser)\n", "")).describe("tool --other").observed["absent"], True)

    def test_a_parser_class_of_the_project(self):
        code = "import argparse\nclass Quiet(argparse.ArgumentParser):\n    def error(self, message):\n        self.exit(3)\nparser = Quiet(prog='tool')\nparser.add_argument('--days', type=int, default=3)\nparser.parse_args()\n"
        self.assertEqual(observed(code, "tool --days")["default"], [{"value": 3}])
        self.assertEqual(read(code).describe("tool --other").observed["absent"], True)
        adds = code.replace("def error(self, message):\n        self.exit(3)", "def __init__(self, **more):\n        super().__init__(**more)\n        self.add_argument('--other')")
        self.assertEqual(read(adds).describe("tool --other").status, "missing")

    def test_a_line_that_shows_what_is_possible(self):
        """`[--all | --only NAME]` uses neither of the two."""
        found = read(PARSER + "which = parser.add_mutually_exclusive_group()\nwhich.add_argument('--all', action='store_true')\nwhich.add_argument('--only')\nparser.add_argument('--rows', type=int)\nparser.parse_args()\n")
        for line, problem in (("tool [--all | --only NAME] [--rows N]", None), ("tool [--all] [--only NAME]", None), ("tool --all --only NAME", "cannot be used together"), ("tool --all --only a --rows 3", "cannot be used together"),
                              ("tool [--all | --none]", "has no option --none")):
            with self.subTest(line):
                shown = found.try_command(line)
                self.assertEqual(shown.status, "resolved")
                problems = " ".join(shown.observed.get("problems", ()))
                self.assertIn(problem, problems) if problem else self.assertEqual(problems, "")

    def test_an_empty_list_is_no_default(self):
        """It only collects what is given. What happens without any stands in the code behind it."""
        code = PARSER + "parser.add_argument('--in', dest='tongues', action='append', default=[])\nargs = parser.parse_args()\nprint(args.tongues)\n"
        self.assertEqual(observed(code, "tool --in")["default"], [{"value": []}])
        self.assertEqual(observed(code.replace("print(args.tongues)", "print(args.tongues or ['en'])"), "tool --in")["default"], [{"value": ["en"]}])
        self.assertEqual(observed(code.replace("default=[]", "default=['ar']"), "tool --in")["default"], [{"value": ["ar"]}])

    def test_a_program_with_hundreds_of_commands(self):
        """All of its declarations are one piece of work, which grows with the program."""
        code = PARSER + "commands = parser.add_subparsers()\ndef add(name):\n    cmd = commands.add_parser(name, help='do ' + name)\n" + "".join(f"    cmd.add_argument('--o{n}', type=int, default={n}, help='number {n}')\n" for n in range(40)) + "    return cmd\n"
        code += "".join(f"add('c{n}')\n" for n in range(300)) + "parser.parse_args()\n"
        found = read(code)
        self.assertTrue(found.programs[0].complete)
        self.assertEqual(found.describe("tool c299 --o39").observed["default"], [{"value": 39}])

    def test_two_programs_of_one_name_are_not_guessed(self):
        found = programs.faces({"a.py": PARSER + "parser.add_argument('--days')\nparser.parse_args()\n", "b.py": PARSER + "parser.add_argument('--weeks')\nparser.parse_args()\n"})
        self.assertEqual(found.describe("tool --days").status, "ambiguous")
        self.assertEqual(found.try_command("tool --days 3").status, "ambiguous")

    def test_no_code_runs(self):
        """Every way in which a file could act while it is read."""
        marker = ROOT / "tests/fixtures/programs/ran.txt"
        code = f"from pathlib import Path\nPath({str(marker)!r}).write_text('x')\n__import__('os').system('echo x > {marker.as_posix()}')\n" + PARSER + "parser.add_argument('--a')\nparser.parse_args()\n"
        self.assertTrue(read(code).programs)
        self.assertFalse(marker.exists())

    def test_endless_and_deep_code_ends(self):
        loops = "def f(n):\n    return f(n + 1)\n" + PARSER + "while True:\n    f(1)\n    break\n" + "x = 1\n" * 200 + "parser.add_argument('--a', default=f(0))\nparser.parse_args()\n"
        self.assertTrue(read(loops).programs)
        wide = PARSER + "for a in range(400):\n    for b in range(400):\n        for c in range(400):\n            pass\nparser.add_argument('--late')\nparser.parse_args()\n"
        found = read(wide.replace("for a", "parser.add_argument('--first')\nfor a", 1))
        self.assertEqual([found.describe(f"tool --{n}").status for n in ("first", "late")], ["resolved", "missing"])
        self.assertIn("not read to its end", found.describe("tool --late").detail)
        busy = PARSER + "parser.add_argument('--first')\n" + "".join(f"def f{n}(p):\n    p.add_argument('--o{n}')\n    f{n + 1}(p)\n" for n in range(40)) + "def f40(p):\n    pass\nf0(parser)\nparser.parse_args()\n"
        self.assertEqual(read(busy).describe("tool --o2").status, "resolved")
        self.assertEqual(read(busy).describe("tool --o39").status, "missing")  # Too deep to follow, so nobody can say that it does not exist.

    def test_broken_files_do_not_hide_the_others(self):
        found = programs.faces({"tool.py": PARSER + "parser.add_argument('--days')\nparser.parse_args()\n", "bad.py": "import argparse\ndef broken(:\n"})
        self.assertEqual([p.root.name for p in found.programs], ["tool"])


class CommandLineTests(unittest.TestCase):
    def test_shell_notation(self):
        text = "$ KEY=1 tool a 'b c' \\\n    --days 3 | sort > out.txt\nsome output\n$ sudo tool \"x\" && echo done # comment"
        self.assertEqual([[w.text for w in x.words] for x in lines(text)], [["tool", "a", "b c", "--days", "3"], ["sort"], ["sudo", "tool", "x"], ["echo", "done"]])
        self.assertEqual(lines(text)[0].shown, "tool a 'b c' --days 3")

    def test_a_comment_above_a_command_is_no_prompt(self):
        def shown(text, language):
            return [x.shown for x in lines(text, language)]
        text = "# Export everything\ntool export --all\n# and then clean\ntool clean"
        for language in ("", "sh", "bash", "powershell", "text"):
            with self.subTest(language):
                self.assertEqual(shown(text, language), ["tool export --all", "tool clean"])
        self.assertEqual(shown("$ tool export\n# a remark\nwrote 3 rows\n$ tool clean", "bash"), ["tool export", "tool clean"])
        # What a terminal shows. The administrator has this prompt, and the rest is output.
        self.assertEqual(shown("# tool export\nwrote 3 rows", "console"), ["tool export"])
        self.assertEqual(shown("# tool export\n# tool clean", ""), ["tool export", "tool clean"])
        self.assertEqual(shown("# tool export\n# tool clean", "bash"), [])

    def test_only_commands_count_in_a_sample_without_a_language(self):
        self.assertEqual([x.shown for x in examples("tool --days 3\nname: value\nimport os\nreturn x;\n{\n")], ["tool --days 3"])
        self.assertEqual(examples("tool --days 3", "python"), [])

    def test_ways_to_start_a_program(self):
        known = [p for f in programs.fixtures() for p in f.programs]
        for text in ("records clean", "./records clean", "uv run records clean", "python -m ferry.main cache", "python product/cli.py clean", "sudo -E records clean", "RECORDS_DAYS=3 records clean"):
            with self.subTest(text):
                self.assertIsNotNone(program_of(lines(text)[0], known))
        for text in ("npm run records", "cat records", "pip install records", "docker run records clean", "$PROGRAM clean"):
            with self.subTest(text):
                self.assertIsNone(program_of(lines(text)[0], known))

    def test_a_problem_names_the_next_step(self):
        known = [p for f in programs.fixtures() for p in f.programs]
        def problems(text):
            line = lines(text)[0]
            return check(line, *program_of(line, known)).problems
        self.assertIn("similar to --format", problems("records export a.csv --fromat csv")[0])
        self.assertIn("it belongs to records serve", problems("records export a.csv --port 80")[0])


class SnapshotTests(unittest.TestCase):
    def test_evidence_names_every_file_behind_a_fact(self):
        from support.views import resolve, selector
        files = programs.source(programs.FOLDER / "records")
        found = resolve(selector("interface", "product/cli.py", "records export --days"), view(files))
        self.assertEqual(found.status, "resolved")
        self.assertIn("file:source:s product/store/settings.toml", found.dependencies)
        self.assertEqual(found.locator.path, "product/cli.py")
        other = resolve(selector("interface", "product/cli.py", "records export --days"), view({**files, "product/store/settings.toml": "[retention]\ndays = 14\n"}))
        self.assertNotEqual(found.content, other.content)
        moved = resolve(selector("interface", "product/cli.py", "records export --days"), view({**files, "product/cli.py": "# comment\n" + files["product/cli.py"]}))
        self.assertEqual(found.content, moved.content)  # Its line changed, not its meaning.

    def test_a_partial_snapshot_proves_nothing(self):
        from support.views import resolve, selector
        files = programs.source(programs.FOLDER / "records")
        found = resolve(selector("interface", "product/cli.py", "records export --nothing"), view(files, gaps=(("*", "limit"),)))
        self.assertEqual(found.status, "inaccessible")


if __name__ == "__main__":
    unittest.main()
