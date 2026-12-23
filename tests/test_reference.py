"""Sample Help: exact effects of every scenario, and the same decisions whether everything or only the affected part is rechecked."""
from __future__ import annotations

from pathlib import Path
import shutil
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests")]

from support import reference, reported
from support.project import ProjectCase


class ReferenceCase(ProjectCase):
    def setUp(self):
        super().setUp()
        self.root = reference.copy(self.base / "start")
        config = self.root / "project.toml"
        self.cli("init", config)
        self.cli("snapshot", config)
        self.cli("claims", config, self.root / "claims.toml")
        self.first = self.run_json("watch", config)
        self.cli("review", "decide", config, "claim:export-example", "--verdict", "supported", "--reason", "Read the function", "--actor", "reviewer")

    def fork(self, name: str) -> Path:
        return Path(shutil.copytree(self.root, self.base / name)) / "project.toml"


class ScenarioTests(ReferenceCase):
    def play(self, part: int, parts: int) -> None:
        for number, scenario in enumerate(reference.scenarios()):
            if number % parts != part:
                continue
            with self.subTest(scenario=scenario["name"]):
                quick, full = self.fork(f"quick-{number}"), self.fork(f"full-{number}")
                for config in (quick, full):
                    reference.apply(config.parent, scenario)
                when = ["--as-of", scenario["as_of"]] if "as_of" in scenario else []
                code = 3 if scenario.get("incomplete") else 1 if scenario["effects"] else 0
                planned = self.run_json("impact", quick, *when, code=code)["result"]
                report = self.run_json("watch", quick, *when, code=code)["result"]
                self.assertEqual(reference.effects(report), reference.expected(scenario))
                self.assertEqual(reference.gaps(report), set(scenario.get("gaps", ())))
                for part in ("direct", "gaps", "related", "assessed"):
                    self.assertEqual(planned[part], report[part], f"the preview shows the same {part} as the recorded run")
                self.assertTrue(all(x["path"] for x in report["direct"]), "every effect has an explanation")
                other = self.run_json("watch", full, "--full", *when, code=code)["result"]
                self.assertEqual(reference.effects(other), reference.expected(scenario))
                self.assertEqual(reference.state(quick), reference.state(full))
                reported.reconcile(self, quick)
                again = self.run_json("watch", quick, *when, code=code if code == 3 else 0)["result"]
                self.assertEqual((again["direct"], again["quiet"]), ([], True))

    def test_part_1(self):
        self.play(0, 4)

    def test_part_2(self):
        self.play(1, 4)

    def test_part_3(self):
        self.play(2, 4)

    def test_part_4(self):
        self.play(3, 4)

    def test_everything_is_supported_at_first(self):
        verdicts = self.first["result"]["standing"]["verdicts"]
        self.assertEqual(verdicts, {"insufficient": 1, "supported": 11})  # The export example waits for a person.


if __name__ == "__main__":
    unittest.main()
