"""The invented collection says what is true about it, and the tool that measures it notices wrong answers."""
from __future__ import annotations

from collections import Counter
from contextlib import redirect_stdout
from dataclasses import replace
import io
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests"), str(ROOT / "tools")]

import scale
from kazproof.evidence.stated import Glossary
from kazproof.project import parse_project
from support.archive import Large
from support.library import FAN_OUT, KINDS, PLACES, RULES, SAYS, REWORDED, THINGS, Library


class LibraryTests(unittest.TestCase):
    def test_the_same_numbers_give_the_same_files(self):
        library = Library(60, 20)
        self.assertEqual(dict(library.files()), dict(Library(60, 20).files()))
        self.assertNotEqual(dict(library.files()), dict(Library(60, 20, seed=2).files()))
        self.assertEqual([len(x) for x in (THINGS, KINDS, PLACES, SAYS, REWORDED)], [60, 20, 40, 8, 8])
        for column in (0, 1):
            for words in (THINGS, KINDS, PLACES):
                self.assertEqual(len({x[column] for x in words}), len(words))
        with self.assertRaisesRegex(ValueError, "different sentences"):
            Library(64_000, 1)

    def test_truth_is_what_the_files_say(self):
        library = replace(Library(200, 80, free=0.0), edits=frozenset(range(0, 1200, 9)), gone=frozenset(range(0, 200, 7)), raised=frozenset({1}), moved=frozenset({3}))
        files = dict(library.files())
        rules = {re.sub(r"\d+", "N", line): line for name, text in files.items() if name.startswith("internal/") for line in text.splitlines()[2::2]}
        seen = Counter()
        for number in range(80):
            lines = files[f"help/{library.place(number)}"].splitlines()[2::2]
            self.assertEqual(len(lines), RULES + 1)
            for line, (_, _, truth) in zip(lines, library.pages[number]):
                rule = rules.get(re.sub(r"\d+", "N", line))
                self.assertEqual(truth, "none" if rule is None else "same" if rule == line else "conflict", (line, rule))
                seen[truth] += 1
            text, told, right = library.loan(number)
            self.assertEqual(lines[-1], text)
            self.assertEqual(right, told == json.loads(files["product/settings.json"])[f"limit_{number // FAN_OUT}"])
            seen["right" if right else "wrong"] += 1
        self.assertTrue(all(seen[x] > 3 for x in ("same", "conflict", "none", "right", "wrong")), seen)
        self.assertEqual(sum(name.startswith("help/ar/") for name in files), 16)

    def test_only_changes_are_written(self):
        with tempfile.TemporaryDirectory() as folder:
            library = Library(30, 10)
            self.assertEqual(library.write(Path(folder)), 30 + 10 + 2 + 3)
            self.assertEqual(library.write(Path(folder)), 0)
            self.assertEqual(replace(library, gone=frozenset({4})).write(Path(folder)), 1)  # The page keeps its text
            self.assertFalse((Path(folder) / "internal/0000/rules-000004.md").exists())


    def test_a_project_that_lists_its_words(self):
        files = {terms: dict(Library(12, 6, terms=terms).files()) for terms in (False, True)}
        project = {k: parse_project(v["project.toml"].encode("utf-8"), ROOT) for k, v in files.items()}
        self.assertEqual([len(project[x].terms) for x in (False, True)], [0, 120])
        self.assertEqual({k for k in files[True] if files[True][k] != files[False][k]}, {"project.toml"})
        words = Glossary(project[True].terms)
        for rule in range(12 * 6):  # Three names in each sentence, the same ones in both languages.
            one, other = ({term for _, _, term, _ in words.find(Library(12, 6).sentence(rule, 10, language), tag)} for language, tag in enumerate(("en", "ar")))
            self.assertEqual((one, len(one)), (other, 3))


class ScaleTests(unittest.TestCase):
    def test_a_whole_trial(self):
        """Every command runs once, a command is ended in the middle, and both workspaces agree afterwards."""
        with tempfile.TemporaryDirectory() as folder:
            done = subprocess.run([sys.executable, "-B", str(ROOT / "tools" / "scale.py"), "--internal", "30", "--published", "10", "--folder", str(Path(folder) / "new"), "--repeat", "1", "--kills", "1"],
                                  capture_output=True, text=True, encoding="utf-8")
            self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
            rows = [line.split("|") for line in done.stdout.splitlines() if line.startswith("| ")]
            self.assertEqual([row[1].strip() for row in rows].count("watch"), 4)
            self.assertIn('Differences between both workspaces: {"comparisons": 0, "decisions": 0, "open findings": 0, "standing": 0, "problems": 0}', done.stdout)
            library = Library(30, 10)
            found = scale.answers(Path(folder) / "new" / "fresh.toml")
            chance = scale.random.Random(1)
            after = [scale.edited(library, chance) for _ in range(2)][-1]
            told = scale.judge(after, found)
            self.assertEqual(told["found conflicts"], told["planted conflicts"])
            self.assertGreater(told["planted conflicts"], 0)
            self.assertEqual(told["found wrong recorded claims"], told["wrong recorded claims"])
            told = told["Arabic sentences with a rule"]
            self.assertEqual(sum(told.values()), sum(truth != "none" for n in (0, 5) for *_, truth in after.pages[n]))
            self.assertEqual(scale.judge(replace(after, gone=frozenset(range(30))), found)["Arabic sentences with a rule"], {})  # Without a document no sentence has a rule
            self.assertGreater(told["without a pair"], told["right pair"])  # Nobody listed the words of this collection
            # A missing answer, a wrong partner and a difference between two workspaces are noticed.
            less = {**found, "comparisons": [x for x in found["comparisons"] if x[0] != "conflict"], "decisions": []}
            self.assertEqual((scale.judge(after, less)["found conflicts"], scale.judge(after, less)["found wrong recorded claims"]), (0, 0))
            other = {**found, "comparisons": [(r, ("internal", "x.md", "Something else."), o, d) if r == "conflict" else (r, g, o, d) for r, g, o, d in found["comparisons"]]}
            self.assertEqual(scale.judge(after, other)["found conflicts"], 0)
            pages = {(place, text): said for n in (0, 5) for rule, number, _ in after.pages[n] for place, text, said in ((after.place(n, 1), after.sentence(rule, number, 1), after.sentence(rule, after.number(rule))),)}
            for governing, name in ((None, "right pair"), ("Something else.", "paired with another rule")):
                every = {**found, "comparisons": [("agrees", ("internal", "x.md", governing or said), ("help", *page), "[]") for page, said in pages.items()]}
                self.assertEqual(set(scale.judge(after, every)["Arabic sentences with a rule"]), {name})
            self.assertGreater(scale.differences(found, less)["comparisons"], 0)
            self.assertGreater(scale.differences(less, found)["decisions"], 0)


class ImportTests(unittest.TestCase):
    def test_an_earlier_audit_is_taken_over(self):
        """An import that was ended in the middle, a restored backup and an imported export hold the same records, and their figures are the known ones."""
        with tempfile.TemporaryDirectory() as folder:
            place = Path(folder) / "new"
            done = subprocess.run([sys.executable, "-B", str(ROOT / "tools" / "scale.py"), "--claims", "240", "--folder", str(place), "--repeat", "1", "--kills", "1"], capture_output=True, text=True, encoding="utf-8")
            self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
            self.assertEqual(re.findall(r"^(.+): 0 differences in ([\d,]+) records$", done.stdout, re.M), [(x, "1,678") for x in ("resumed import", "restored backup", "imported export")])  # 240 claims, places and imported and own answers, 228 links, selectors and pieces of evidence, 20 findings, 10 pages, 2 sources and captures
            one, other = (scale.contents(place / f"{x}.toml") for x in ("project", "plain"))
            self.assertEqual(scale.differences(one, scale.contents(place / "restored.toml")), dict.fromkeys(one, 0))
            apart = scale.differences(other, one)  # The second one was never evaluated.
            self.assertEqual((apart["decision"], apart["evidence"], apart["claim"]), (240, 228, 0))
            self.assertEqual([scale.sound(*x) for x in (([], {"claim": 0}, {"claim": 0}), (["damaged"], {"claim": 0}), ([], {"claim": 0}, {"claim": 1}))], [True, False, False])
            def run(trial, *_, **__):
                trial.rows.append({"median": 1})
                return '{"result": {"standing": {"verdicts": {}, "findings": {}}}}'
            with patch.object(scale.Trial, "run", run), patch.object(scale, "interrupted", return_value=True), \
                    patch.object(scale, "contents", return_value={"claim": [], "problems": []}), patch.object(scale, "size", return_value=0), redirect_stdout(io.StringIO()) as out:
                self.assertEqual(scale.take_over(Path(folder) / "none", 24, 1, 1, scale.random.Random(1)), 1)  # Figures that are not the known ones
            self.assertIn('Found    {"claims": 0', out.getvalue())

    def test_truth_about_an_archive_is_what_it_says(self):
        large = Large(1200)
        rows = {row["id"]: row["verdict"] for verdicts in (large.first, large.second) for row in large.rows(verdicts)}
        self.assertEqual(len(rows), 1200)
        self.assertEqual(large.truth["verdicts"], {"contradicted": sum(v == "FALSE" for v in rows.values()), "insufficient": sum(v == "UNVERIFIED" for v in rows.values()), "supported": sum(v == "TRUE" for v in rows.values())})
        self.assertTrue(all(large.truth["findings"].values()), large.truth)
        self.assertLessEqual({large.first[n] for n in large.withdrawn}, {"FALSE"})


class ArgumentTests(unittest.TestCase):
    def test_a_folder_that_exists_is_refused(self):
        with tempfile.TemporaryDirectory() as folder:
            done = subprocess.run([sys.executable, "-B", str(ROOT / "tools" / "scale.py"), "--folder", folder], capture_output=True, text=True, encoding="utf-8")
            self.assertEqual(done.returncode, 2)
            self.assertIn("Name a new folder", done.stderr)
            self.assertEqual(list(Path(folder).iterdir()), [])


if __name__ == "__main__":
    unittest.main()
