"""Program files in a package for the judge: which ones stand there whole, which parts of a large one, and the second round for those that it asks for."""
from __future__ import annotations

import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests")]

from kazproof.app import judge_code, judge_run
from support import models
from support.project import ProjectCase, source_toml
from test_judge_pages import PageCase

LOCK = '"""Locking of accounts."""\nfrom .limits import TRIES\n\n\ndef lock(account, failed):\n    """Close an account after too many wrong passwords."""\n    if failed >= TRIES:\n        account.locked = True\n    return account\n'
LIMITS = '"""Numbers."""\nTRIES = 5\nSIZE = 40\n'
PAGE = "# Accounts\n\nAn account is locked after 3 wrong passwords.\n\nThe box is made of paper.\n"


class BlockTests(unittest.TestCase):
    ROWS = [(n, x) for n, x in enumerate(["import a", "", "# One", "def one():", "    if a:", "        return 1", "    return 2", "", "class Two {", "  go() {", "    b()", "  }", "}", "x = 1"], 1) if x]

    def part(self, line: int, **more) -> list[str]:
        first, last = judge_code.block(self.ROWS, line, **more)
        return [x for _, x in self.ROWS[first:last + 1]]

    def test_the_whole_function_with_its_remark(self):
        self.assertEqual(self.part(6), ["# One", "def one():", "    if a:", "        return 1", "    return 2"])

    def test_the_closing_line_belongs_to_it(self):
        self.assertEqual(self.part(11), ["class Two {", "  go() {", "    b()", "  }", "}"])

    def test_a_line_of_its_own_is_only_that_line(self):
        self.assertEqual(self.part(14), ["x = 1"])

    def test_a_block_that_is_too_long_gives_the_one_inside(self):
        with patch.object(judge_code, "BLOCK", 30):
            self.assertEqual(self.part(11), ["  go() {", "    b()", "  }"])

    def test_a_table_of_settings(self):
        rows = [(n, x) for n, x in enumerate(["a = 1", "[one]", "b = 2", "[two]", "c = 3", "d = 4"], 1)]
        self.assertEqual(judge_code.block(rows, 5, tables=True), (3, 5))
        self.assertEqual(judge_code.block(rows, 1, tables=True), (0, 0))


class CodeCase(PageCase):
    def setUp(self):
        ProjectCase.setUp(self)
        self.write("guide/accounts.md", PAGE)
        self.write("product/lock.py", LOCK)
        self.write("product/limits.py", LIMITS)
        for n in range(4):
            self.write(f"product/other{n}.py", f"def part{n}():\n    return 'nothing {n}'\n")
        self.configure(source_toml("guide"), source_toml("product", role="behavior"))
        self.cli("init", self.config)
        self.cli("compare", self.config, code=None)
        self.cli("audit", self.config, code=None)

    def part(self, text: str, head: str) -> str:
        return text.partition(f"=== {head} ===\n")[2].partition("\n===")[0]

    def undecided(self, told: dict, **more) -> dict:
        return self.reply(told, **more)


class CodeTests(CodeCase):
    def test_a_file_that_speaks_of_the_page_stands_there_whole(self):
        told = self.page()
        decides = self.part(told["text"], "WHAT DECIDES")
        self.assertIn("--- product/lock.py\n" + "\n".join(x for x in LOCK.splitlines() if x), decides)
        self.assertIn("product/limits.py", self.part(told["text"], "ALL FILES"))
        self.assertIn("What decides here is also the program itself", told["text"])
        self.assertFalse(told["package"]["complete"])

    def test_a_project_without_a_program_hears_nothing_of_it(self):
        self.configure(source_toml("guide"), source_toml("product", role="obligation", extra='approval = "approved"'))
        self.cli("compare", self.config, code=None)
        self.cli("audit", self.config, code=None)
        text = self.page()["text"]
        self.assertNotIn("the program itself", text)
        self.assertNotIn("ALL FILES", text)

    def test_a_large_file_gives_only_the_part_that_speaks_of_the_page(self):
        with patch.object(judge_code, "LARGE", 60):
            decides = self.part(self.page()["text"], "WHAT DECIDES")
        self.assertIn("--- product/lock.py  (only the parts that seem to speak of this page)", decides)
        self.assertIn("def lock(account, failed):", decides)

    def test_very_many_files_are_told_by_their_folders(self):
        with patch.object(judge_code, "LISTED", 4):
            listed = self.part(self.page()["text"], "ALL FILES")
        self.assertIn("product/  (6 files)", listed)

    def test_a_judge_gets_the_files_that_it_asks_for(self):
        with patch.object(judge_code, "ROOM", 0), patch.object(judge_code, "LEAST", len(LOCK) + 5):
            told = self.page()
            self.assertNotIn("TRIES = 5", told["text"])
            wrong = self.number("locked after", told["text"])
            done = self.give({**self.undecided(told), "look": ["product/limits.py", "product/none.py"]}, code=3)
            self.assertIn(wrong, done["open"])
            self.assertEqual((done["stored"], done["refused"], done["missing"]), (0, 0, []))
            self.assertEqual({tuple(x["look"]) for x in done["items"] if x["state"] == "open"}, {("product/limits.py",)})
            again = self.page("--page", "guide/accounts.md", "--with", "product/limits.py")
        self.assertIn("TRIES = 5", again["text"])
        self.assertNotIn("def lock", again["text"])
        self.assertNotIn("ALL FILES ===", again["text"])
        proof = [{"file": "product/limits.py", "quote": "TRIES = 5"}]
        done = self.give(self.reply(again, wrong=[{"q": wrong, "verdict": "contradicted", "reason": "Five and not three.", "proof": proof, "change": "A", "severity": "High"}]), code=0)
        self.assertEqual((done["open"], done["left"]["total"]), ([], 0))
        rows = [x for g in self.run_json("judge", "answers", self.config, "--which", "nothing", code=(0, 1, 3))["result"]["groups"] for x in g["shown"]]
        self.assertEqual([x["text"] for x in rows], ["The box is made of paper."])
        self.assertEqual({"product/lock.py", "product/limits.py"} - set(rows[0]["looked"]), set())

    def test_undecided_rests_on_the_files_that_were_shown(self):
        self.give(self.undecided(self.page()), code=0)
        rows = [x for g in self.run_json("judge", "answers", self.config, "--which", "nothing", code=(0, 1, 3))["result"]["groups"] for x in g["shown"]]
        self.assertTrue(all("product/lock.py" in x["looked"] for x in rows), rows)
        self.write("product/lock.py", LOCK.replace("too many", "a few"))
        self.cli("watch", self.config, code=None)
        self.assertGreater(self.page()["left"]["total"], 0)

    def test_a_file_that_was_seen_is_not_given_again(self):
        done = self.give({**self.undecided(self.page()), "look": ["product/lock.py"]}, code=0)
        self.assertEqual((done["open"], done["left"]["total"]), ([], 0))

    def test_only_files_that_decide(self):
        for bad in ("guide/accounts.md", "product/../project.toml", "nothing/x.py", "project.toml"):
            self.cli("judge", "next", self.config, "--page", "guide/accounts.md", "--with", bad, code=2)
        self.cli("judge", "next", self.config, "--with", "product/lock.py", code=2)
        self.cli("judge", "next", self.config, "--page", "guide/none.md", code=2)
        done = self.give({**self.undecided(self.page()), "look": ["guide/accounts.md", "product/../project.toml", 7]}, code=0)
        self.assertEqual(done["open"], [])


class RoundTests(CodeCase):
    def go(self, answer, sources: str = '["guide", "product"]', calls: int = 50) -> tuple[dict, list]:
        fake = models.Fake(answer)
        place = Path(self.enterContext(tempfile.TemporaryDirectory())) / "allowed.toml"
        place.write_text(f'schema = 1\nproject = "sample-help"\n[[assistance]]\nname = "local"\nkind = "command"\nmodel = "invented-1"\ncommand = [{json.dumps(sys.executable)}]\nsources = {sources}\npurposes = ["judge"]\nuntil = "2099-01-01T00:00:00Z"\nanswer = 4096\ncalls = {calls}\ninput_tokens = 5000000\n'
                         'output_tokens = 500000\nretention = "Nothing leaves this computer."\ncost = "0"\ncurrency = "USD"\nprice_input = "0"\nprice_output = "0"\n', encoding="utf-8")
        with patch.object(judge_run, "provider_for", lambda rule: fake), patch.object(judge_code, "ROOM", 0), patch.object(judge_code, "LEAST", len(LOCK) + 5):
            return self.run_json("judge", "run", self.config, "--permissions", place, "--limit", "1", code=(0, 3))["result"], fake.requests

    def said(self, request, look=("product/limits.py",)) -> dict:
        second = "TRIES = 5" in request.material
        names = self.names(request.material)
        wrong = next(q for x, q in names.items() if "locked after" in x)
        told = {"package": "", "wrong": [], "supported": [], "partial": [], "no_claim": [q for q in names.values() if q != wrong], "undecided": [wrong]}
        if second:
            told |= {"undecided": [], "wrong": [{"q": [wrong], "verdict": "contradicted", "reason": "Five and not three.", "proof": [{"file": "product/limits.py", "line": 0, "quote": "TRIES = 5"}], "change": "A", "severity": "High", "cause": ""}]}
        return told if second else told | {"look": list(look)}

    def test_a_model_gets_one_second_round_with_these_sentences_alone(self):
        done, requests = self.go(self.said)
        self.assertEqual((len(requests), done["requests"], done["left"]["total"], done["refused"], done["open"]), (2, 2, 0, 0, []))
        self.assertEqual(list(self.names(requests[1].material)), ["An account is locked after 3 wrong passwords."])
        self.assertIn("1| # Accounts", requests[1].material)
        self.assertNotIn('"look"', requests[1].instructions)
        self.assertEqual(self.run_json("judge", "answers", self.config, code=(0, 1, 3))["result"]["places"], 1)

    def test_a_slip_in_the_second_round_is_asked_once_more_with_the_same_files(self):
        def answer(request):
            told = self.said(request)
            for x in told["wrong"] if "not taken:" not in request.material else ():
                x["proof"][0]["quote"] = "TRIES = 6"
            return told
        done, requests = self.go(answer)
        self.assertEqual((len(requests), done["requests"], done["left"]["total"], done["refused"], done["open"]), (3, 3, 0, 0, []))
        self.assertIn("“TRIES = 6” does not stand in product/limits.py", requests[2].material)
        self.assertIn("TRIES = 5", requests[2].material.partition("=== THE SENTENCES TO JUDGE ===")[0])
        self.assertNotIn('"look"', requests[2].instructions)

    def test_a_model_that_asks_for_nothing_useful_gets_no_second_round(self):
        done, requests = self.go(lambda request: self.said(request, ["guide/accounts.md", "project.toml", "../x"]))
        self.assertEqual((len(requests), done["left"]["total"]), (1, 0))

    def test_what_the_permission_does_not_name_is_never_sent(self):
        done, requests = self.go(lambda request: {"package": "", "wrong": [], "supported": [], "partial": [], "no_claim": [], "undecided": list(self.names(request.material).values())}, '["guide"]')
        self.assertEqual(len(requests), 1)
        self.assertNotIn("product/", requests[0].material + requests[0].instructions)

    def test_a_second_round_that_finds_no_room_leaves_the_sentence_waiting(self):
        done, requests = self.go(self.said, calls=1)
        self.assertEqual((len(requests), done["left"]["total"]), (1, 1))
        self.assertIn("may use 1 request", done["stopped"])


if __name__ == "__main__":
    unittest.main()
