"""The acceptance matrix names real tasks, files and tests, and its totals are right."""
from __future__ import annotations

import ast
from contextlib import redirect_stdout
import io
from pathlib import Path
import re
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests"), str(ROOT / "tools")]

import verify
import work

MATRIX = ROOT / "handoff/ACCEPTANCE_MATRIX.md"
STATES = ("IMPLEMENTED_AND_TESTED", "IMPLEMENTED_AWAITING_INDEPENDENT_REVIEW", "PARTIAL", "BLOCKED", "NOT_IMPLEMENTED")
BUILT = STATES[:3]


def rows(text: str) -> dict[str, dict[str, str]]:
    """The cells of each row by the names of the columns, for all tables with a status."""
    found: dict[str, dict[str, str]] = {}
    names: list[str] = []
    for line in text.splitlines():
        cells = [c.strip() for c in line.strip().strip("|").split(" | ")] if line.startswith("|") else []
        if not cells:
            names = []
        elif not names:
            names = cells
        elif not set(line) <= set("|-: ") and names[0] in ("Task", "ID"):
            if len(cells) != len(names) or cells[0] in found:
                raise ValueError(f"unreadable or repeated row: {line[:80]}")
            found[cells[0]] = dict(zip(names, cells))
    return found


def totals(found: dict[str, dict[str, str]]) -> str:
    """The table of the totals, as it has to stand in the page."""
    parts = {"Register": lambda i: i.startswith("S"), "Plan": lambda i: i.startswith("P"), "Design": lambda i: i.startswith("D"), "Quality": lambda i: i.startswith("Q")}
    lines = ["| Status | " + " | ".join(parts) + " | All |", "| --- | " + "---: | " * len(parts) + "---: |"]
    for state in STATES:
        counts = [sum(row["Status"] == f"`{state}`" and mine(i) for i, row in found.items()) for mine in parts.values()]
        lines.append(f"| `{state}` | " + " | ".join(map(str, [*counts, sum(counts)])) + " |")
    return "\n".join(lines)


def tests() -> set[str]:
    names = set()
    for path in (ROOT / "tests").glob("test_*.py"):
        names.add(path.stem)
        for part in ast.parse(path.read_text(encoding="utf-8")).body:
            if isinstance(part, ast.ClassDef):
                names.add(f"{path.stem}.{part.name}")
                names |= {f"{path.stem}.{part.name}.{f.name}" for f in part.body if isinstance(f, ast.FunctionDef) and f.name.startswith("test")}
    return names


class MatrixTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.text = MATRIX.read_text(encoding="utf-8")
        cls.rows = rows(cls.text)

    def test_every_task_has_a_row(self):
        tasks = work.register(ROOT)
        self.assertEqual({i for i in self.rows if i.startswith("S")}, set(tasks))

    def test_every_name_exists(self):
        known = tests()
        for ident, row in self.rows.items():
            code, checks = re.findall(r"`([^`]+)`", row["Code"]), re.findall(r"`([^`]+)`", row["Tests"])
            with self.subTest(ident):
                self.assertEqual([c for c in code if not ((ROOT / c).exists() or (ROOT / "src/kazproof" / c).exists())], [])
                self.assertEqual([c for c in checks if c not in known], [])

    def test_what_is_built_has_code_and_tests_and_the_rest_a_reason(self):
        for ident, row in self.rows.items():
            state = row["Status"].strip("`")
            with self.subTest(ident):
                self.assertIn(state, STATES)
                self.assertEqual(state in BUILT, row["Code"] != "-" and row["Tests"] != "-")
                if state != BUILT[0]:
                    self.assertNotEqual(row["What is limited or open"], "-")

    def test_the_totals(self):
        """After a change of a status, `python tests/test_matrix.py --write` puts the right table in."""
        self.assertIn(totals(self.rows), self.text)

    def test_the_report_tells_the_same_totals(self):
        report = (ROOT / "handoff/IMPLEMENTATION_REPORT.md").read_text(encoding="utf-8")
        built, waits, part, blocked, none = (sum(row["Status"] == f"`{state}`" for row in self.rows.values()) for state in STATES)
        self.assertEqual(none, 1)
        self.assertIn(f"Of {len(self.rows)} requirements in plan, design, quality checks and register, {built} are implemented and tested, {waits} wait for the judgement of somebody else, "
                      f"{part} are done in part, {blocked} are blocked and one is left out on purpose.", report)

    def test_nothing_that_needs_another_person_counts_as_done(self):
        for ident in ("S01-06", "S02-06", "S03-06", "S04-06", "S05-06", "S06-07", "S07-05", "S08-06", "S09-06", "S09-07", "S10-05", "S11-06", "S12-03", "S12-04", "S13-08"):
            self.assertEqual(self.rows[ident]["Status"], "`BLOCKED`", ident)

    def test_a_row_that_cannot_be_read_is_refused(self):
        head = "| ID | Status |\n| --- | --- |\n"
        self.assertEqual(rows(head + "| Q1 | `PARTIAL` |\n"), {"Q1": {"ID": "Q1", "Status": "`PARTIAL`"}})
        for wrong in ("| Q1 |\n", "| Q1 | a |\n| Q1 | b |\n"):
            with self.assertRaises(ValueError):
                rows(head + wrong)


class VerifyTests(unittest.TestCase):
    """The one command for everything must not end well if one part fails."""

    def run_checks(self, *checks: tuple[str, str]) -> tuple[int, str]:
        out = io.StringIO()
        with patch.object(verify, "CHECKS", [(name, "a check", ("-c", code)) for name, code in checks]), patch.object(verify, "git", return_value=""), redirect_stdout(out):
            code = verify.main([])
        return code, out.getvalue()

    def test_every_check_exists(self):
        self.assertEqual([command[0] for _, _, command in verify.CHECKS if not (ROOT / command[0]).is_file()], [])

    def test_one_failure_is_enough(self):
        code, told = self.run_checks(("good", "print('fine')"), ("bad", "print('the reason'); raise SystemExit(3)"), ("last", "print('still run')"))
        self.assertEqual(code, 1)
        for part in ("fine", "the reason", "FAILED with 3", "still run", "FAILED: bad"):
            self.assertIn(part, told)
        self.assertNotIn("ALL OK", told)

    def test_all_are_right(self):
        code, told = self.run_checks(("good", "print('first\\nlast line')"))
        self.assertEqual((code, "ALL OK" in told, "first" in told, "last line" in told), (0, True, False, True))


if __name__ == "__main__":
    if sys.argv[1:] == ["--write"]:
        page = MATRIX.read_text(encoding="utf-8")
        head, _, rest = page.partition("## Totals\n\n")
        MATRIX.write_text(head + "## Totals\n\n" + totals(rows(page)) + "\n\n" + rest[rest.index("## Register"):], encoding="utf-8", newline="\n")
    else:
        unittest.main()
