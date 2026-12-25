"""The instructions for agents: a folder that follows the open format, and says only what the console can do."""
from __future__ import annotations

import json
from pathlib import Path
import re
import shlex
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests")]

from kazproof.app import skills
from kazproof.interfaces import agent
from kazproof.interfaces.cli import parse, parser
from support.causes import CauseCase
from support.project import ProjectCase

GIVEN = {k: v.decode("utf-8") for k, v in skills.files().items()}
MAIN = GIVEN["SKILL.md"]
FRONT = dict(x.split(": ", 1) for x in MAIN.split("---\n")[1].splitlines())
BLOCK = re.compile(r"^```sh\n(.*?)^```\n", re.M | re.S)
COMMANDS = [line for text in GIVEN.values() for block in BLOCK.findall(text) for line in block.splitlines()]


class FormatTests(unittest.TestCase):
    def test_the_head_follows_the_format(self):
        self.assertEqual(set(FRONT), {"name", "description", "compatibility"})
        self.assertRegex(FRONT["name"], r"\A[a-z0-9]+(-[a-z0-9]+)*\Z")
        self.assertEqual(FRONT["name"], skills.NAME)
        self.assertLessEqual(len(FRONT["description"]), 1024)
        self.assertLessEqual(len(FRONT["compatibility"]), 500)
        self.assertTrue(MAIN.startswith("---\n"))
        self.assertLess(len(MAIN.splitlines()), 500)

    def test_every_link_leads_to_a_file_of_the_folder(self):
        for name, text in GIVEN.items():
            for link in re.findall(r"\]\(([^)#]+)\)", text):
                self.assertIn((Path(name).parent / link).as_posix(), GIVEN)

    def test_every_command_exists_and_only_reads(self):
        asked = [x for x in COMMANDS if x.split()[1] == "agent"]
        self.assertEqual(len(asked), 3)
        for command in asked:  # They print something, and the printed text says what to do.
            args = parse(parser(), shlex.split(command)[1:])
            self.assertIn(args.action, ("projects", "prompt"), command)
        self.assertEqual({"_".join(x.split()[1:3]) if x.split()[1] == "judge" else x.split()[1] for x in COMMANDS if x not in asked}, {t.name for t in agent.TOOLS})
        for command in set(COMMANDS) - set(asked):
            args = parse(parser(), shlex.split(command)[1:])
            self.assertTrue(args.json, command)
            if args.command == "impact":
                self.assertTrue(args.keep_nothing, command)

    def test_it_names_only_options_and_commands_that_exist(self):
        def options(command) -> set[str]:
            return {o for a in command._actions for o in (*a.option_strings, *(x for inner in (a.choices.values() if isinstance(a.choices, dict) else ()) for x in options(inner)))}
        known = options(parser())
        for option in set(re.findall(r"`(--[a-z-]+)", "".join(GIVEN.values()))):
            self.assertIn(option, known)


class FieldTests(CauseCase):
    """The table of fields names what the results have, and nothing else."""

    def fields(self, title: str) -> set[str]:
        section = GIVEN["references/results.md"].split(f"\n## {title}\n")[1].split("\n## ")[0]
        rows = [x.split("|")[1] for x in section.split("| Field of ")[0].splitlines() if x.startswith("| `")]
        return {name for row in rows for name in re.findall(r"`(\w+)`", row)}

    def test_the_fields_of_each_result(self):
        self.evaluate()
        told = self.result("next", self.config)
        self.assertLessEqual(self.fields("next"), set(told))
        words = GIVEN["references/results.md"]
        for field in ("places", "mechanism", "remedy", "owner", "fix"):
            self.assertIn(field, told["items"][0])
            self.assertIn(f"`{field}`", words)
        for field in ("statement", "actual", "evidence"):
            self.assertIn(field, told["items"][0]["places"][0])
        self.assertLessEqual({"text", "complete", "under", "holds_for"}, set(told["items"][0]["places"][0]["statement"]))
        self.write("product/settings.toml", self.SETTINGS.replace("rows = 400", "rows = 500"))
        told = self.result("impact", self.config, "--keep-nothing", "--limit", "20", code=(0, 1))
        self.assertLessEqual(self.fields("impact"), set(told))
        self.assertLessEqual({"before", "after", "state", "reason", "path"}, set(told["direct"][0]))
        told = self.result("explain", self.config, "claim:rows")
        self.assertLessEqual({"claim", "occurrences"}, set(told))
        self.assertLessEqual({"decision", "evidence", "set_aside", "history"}, set(told["occurrences"][0]["questions"][0]))
        told = self.result("uses", self.config, "product/settings.toml")
        self.assertLessEqual({"distance", "path"}, set(told["dependents"][0]))


class WriteTests(ProjectCase):
    def skill(self, code: int = 0) -> str:
        return self.cli("agent", "skill", "--output", self.base / "skills", code=code)

    def test_it_writes_the_folder_and_nothing_twice(self):
        self.assertIn("2 files written", self.skill())
        root = self.base / "skills" / "kazproof"
        self.assertEqual({p.relative_to(root).as_posix(): p.read_bytes() for p in root.rglob("*") if p.is_file()}, skills.files())
        self.assertIn("already", self.skill())

    def test_a_changed_file_stays_as_it_is(self):
        self.skill()
        path = self.write("skills/kazproof/references/results.md", "Mine")
        (self.base / "skills/kazproof/SKILL.md").unlink()
        self.skill(code=2)
        self.assertEqual(path.read_text(encoding="utf-8"), "Mine")
        self.assertFalse((self.base / "skills/kazproof/SKILL.md").exists(), "a refusal writes nothing at all")
        self.assertIn("references/results.md", self.stderr)

    def test_other_line_ends_are_no_change(self):
        self.skill()
        path = self.base / "skills/kazproof/SKILL.md"
        path.write_bytes(path.read_bytes().replace(b"\n", b"\r\n"))
        self.assertIn("already", self.skill())

    def test_a_file_in_place_of_a_folder_is_refused(self):
        self.write("skills", "")
        self.skill(code=2)
        self.assertIn("name a folder", self.stderr)
        (self.base / "skills").unlink()
        self.write("skills/kazproof", "")
        self.skill(code=2)
        self.assertIn("name a folder", self.stderr)


class TeachTests(ProjectCase):
    """The two folders of an account in which agents look for skills."""

    def setUp(self):
        super().setUp()
        account = patch.object(skills, "home", lambda: self.base / "account")
        account.start()
        self.addCleanup(account.stop)
        self.places = [self.base / "account" / x / "kazproof" for x in (".claude/skills", ".agents/skills")]

    def teach(self, *words: str, code: int = 0) -> dict:
        return self.result("agent", "skill", *words, code=code)

    def states(self) -> list[str]:
        return [x["state"] for x in self.teach("--state")["places"]]

    def test_once_for_every_agent(self):
        self.assertEqual(self.states(), ["none", "none"])
        self.assertFalse((self.base / "account").exists(), "looking writes nothing")
        self.assertEqual(self.teach()["written"], [str(x) for x in self.places])
        for place in self.places:
            for name, data in skills.files().items():
                self.assertEqual((place / name).read_bytes(), data)
            self.assertFalse((place / skills.HERE).exists(), "KazProof runs from a folder here, so there is no such beginning")
        self.assertEqual(self.states(), ["ready", "ready"])
        self.assertEqual(self.teach()["written"], [])

    def test_an_installed_one_says_how_a_command_begins(self):
        with patch("kazproof.interfaces.window.installed.python", lambda: Path(sys.executable)):
            self.teach()
            self.assertEqual(self.states(), ["ready", "ready"])
        for place in self.places:
            told = (place / skills.HERE).read_text(encoding="utf-8")
            self.assertIn("-m kazproof", told)
            self.assertIn(Path(sys.executable).name, told)
        self.assertEqual(self.states(), ["old", "old"], "another installation begins its commands in another way")

    def test_an_update_replaces_its_own_files_only(self):
        with patch.object(skills, "files", lambda: {"SKILL.md": b"Older\n", "references/former.md": b"Gone later\n"}):
            self.teach()
        self.assertEqual(self.states(), ["old", "old"])
        self.teach()
        self.assertEqual(self.states(), ["ready", "ready"])
        self.assertFalse((self.places[0] / "references/former.md").exists())
        (self.places[1] / "SKILL.md").write_text("Mine", encoding="utf-8")
        self.assertEqual(self.states(), ["ready", "changed"])
        with patch.object(skills, "files", lambda: {"SKILL.md": b"Newer\n"}):
            self.cli("agent", "skill", code=2)
        self.assertEqual((self.places[1] / "SKILL.md").read_text(encoding="utf-8"), "Mine")
        self.assertEqual((self.places[0] / "SKILL.md").read_bytes(), skills.files()["SKILL.md"], "a refusal writes nothing at all")

    def test_a_folder_of_somebody_else_stays(self):
        mine = self.write("account/.claude/skills/kazproof/notes.md", "Mine")
        self.cli("agent", "skill", code=2)
        self.assertEqual(mine.read_text(encoding="utf-8"), "Mine")
        self.assertFalse(self.places[1].exists())

    def test_take_it_out_again(self):
        other = self.write("account/.agents/skills/another/SKILL.md", "Another")
        self.teach()
        (self.places[1] / "SKILL.md").write_text("Mine", encoding="utf-8")
        told = self.teach("--remove")
        self.assertEqual(told["kept"], [str(self.places[1] / "SKILL.md")])
        self.assertFalse(self.places[0].exists())
        self.assertEqual([x.name for x in self.places[1].iterdir()], ["SKILL.md"])
        self.assertTrue(other.exists())
        self.assertEqual(self.teach("--remove")["removed"], [])

    def test_the_projects_of_this_person(self):
        self.assertIsInstance(json.loads(self.cli("agent", "projects", "--json"))["result"]["projects"], list)


if __name__ == "__main__":
    unittest.main()
