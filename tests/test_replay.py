"""One revision, seen in every way: on the console, by the job of a service, before the commit, and by an agent. All of them have to say the same, and none may change anything."""
from __future__ import annotations

from contextlib import chdir
import json
from pathlib import Path
import shutil
import socket
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests")]

from kazproof.app.findings import WRONG
from kazproof.app.upcoming import STAGES
from kazproof.domain import records as r
from kazproof.interfaces import agent, cli
import test_agent as clients
import test_checks_integration as jobs

KEPT, DAYS = ("product/limits.toml", "kept = 30", "kept = 50"), ("product/limits.toml", "days = 7", "days = 9")
ENGLISH, ARABIC = ("guide/en/limits.md", "keep 30 files", "keep 50 files"), ("guide/ar/limits.md", "بـ 30 ملفًا", "بـ 50 ملفًا")
# What a change does, how many problems of each severity it brings, and how many statements ask a person again.
CHANGES = {
    "only the product": ((KEPT,), {"Medium": 2}, 0),
    "the product and one language": ((KEPT, ENGLISH), {"High": 1, "Medium": 1}, 1),
    "everything together": ((KEPT, ENGLISH, ARABIC), {}, 2),
    "only one page": ((ENGLISH,), {"High": 1}, 1),
    "two values": ((KEPT, DAYS), {"Medium": 4}, 0),
    "a sentence less": ((("guide/en/limits.md", "Deleted files stay in the bin for 7 days.\n", ""),), {"Medium": 1}, 1),
    "words that nobody reads": ((("product/limits.toml", "# Limits of", "# All limits of"),), {}, 0),
}
BIGGEST = 65_536  # characters that a service accepts in one comment


class ReplayCase(jobs.JobCase):
    def setUp(self):
        super().setUp()
        self.config, self.state = self.repo / "project.toml", self.base / "state"
        for command, *more in (("init",), ("snapshot",), ("claims", self.repo / "claims.toml"), ("audit",)):
            self.cli(command, self.config, *more, "--state-dir", self.state)

    def files(self, *folders: Path) -> dict[str, bytes]:
        return {p.relative_to(self.base).as_posix(): p.read_bytes() for folder in folders for p in sorted(folder.rglob("*")) if p.is_file() and not p.name.endswith(("-wal", "-shm"))}

    def check(self, *args: object) -> dict:
        return self.run_json("change", "check", "project.toml", "--repository", self.repo, *args, code=None)["result"]

    def ask(self, name: str, state: Path, **given: object) -> dict:
        return self.tell(name, state, **given)["result"]

    def tell(self, name: str, state: Path, **given: object) -> dict:
        """What an agent gets from the server."""
        caught = []
        with patch.object(agent, "serve", lambda run, **options: caught.append(run)):
            self.assertEqual(cli.main(["agent", "serve", str(self.config), "--state-dir", str(state)]), 0)
        with patch.object(socket, "socket", side_effect=AssertionError("a connection was opened")):
            found = clients.Talk(caught[0]).call(name, **given)["result"]
        self.assertFalse(found.get("isError"), found)
        return found["structuredContent"]

    @staticmethod
    def found(rows: list[dict]) -> list[tuple]:
        """Findings of a check in their order: ID, severity, owner and places."""
        return [(x["finding"], x["severity"], x["owner"], tuple(p["id"] for p in x["places"])) for x in rows]

    @staticmethod
    def asked(rows: list[dict]) -> set[tuple]:
        return {(x["kind"], x["id"], x["question"]) for x in rows}


class ReplayTests(ReplayCase):
    def test_every_way_says_the_same(self):
        for name, (edits, severities, questions) in CHANGES.items():
            with self.subTest(name):
                self.git("repo", "checkout", "-q", "-B", "feature", "main")
                state = shutil.copytree(self.state, self.base / f"state of {name}")
                for edit in edits:
                    self.edit(*edit)
                self.git("repo", "add", "-A")
                staged = self.check("--staged")
                self.git("repo", "commit", "-q", "-m", name)
                before = self.files(self.repo, state)

                console = self.check("--base", "main")
                expected = self.found(console["new"])
                self.assertEqual({s: n for s in r.SEVERITIES if (n := sum(x[1] == s for x in expected))}, severities)
                self.assertEqual(len([x for x in console["questions"] if x["kind"] == "recheck"]), questions)

                code, summary = self.job("main")
                job = json.loads((self.base / "result" / "change.json").read_text(encoding="utf-8"))["result"]
                self.assertEqual((code, job["id"]), (0, console["id"]), self.said)
                known = self.check("--base", "main", "--state-dir", state)
                for way, result in (("job", job), ("staged", staged), ("with a workspace", known)):
                    self.assertEqual(self.found(result["new"]), expected, way)
                    self.assertEqual(self.asked(result["questions"]), self.asked(console["questions"]), way)
                self.assertIn(f"**New problems:** {len(expected)}" if expected or questions else "adds no problem", summary)

                seen = self.ask("impact", state)
                wrong = [(x["severity"], x["owner"], x["occurrence"]) for x in seen["direct"] if x["after"] in WRONG and x["state"] != "gone"]
                self.assertEqual(sorted(wrong), sorted((severity, owner, place) for _, severity, owner, places in expected for place in places), "impact")
                self.assertEqual([x[0] for x in wrong], [x[1] for x in expected for _ in x[3]], "the gravest first")
                self.assertEqual({x["occurrence"] for x in seen["direct"] if x["state"] == "gone"}, {x["id"] for x in console["questions"] if x["kind"] == "recheck"})
                self.assertEqual(self.files(self.repo, state), before, "looking changes nothing")

                self.cli("watch", self.config, "--state-dir", state, code=None)
                work = self.ask("next", state, limit=10)
                self.assertEqual(work["left"], 0)
                listed = [(p["finding"], p["severity"], x["owner"], p["statement"]["occurrence"]) for x in work["items"] if x["kind"] == "correct" for p in x["places"]]
                self.assertEqual(sorted(listed), sorted((ident, severity, owner, place) for ident, severity, owner, places in expected for place in places), "next")
                stages = {x["id"]: x["stage"] for x in self.run_json("review", "search", self.config, "--limit", "200", "--state-dir", state, code=None)["result"]["items"]}
                ranks = [(min(STAGES.index(stages[p["finding"]]) for p in x["places"]), r.SEVERITIES.index(x["severity"])) for x in work["items"] if x["kind"] == "correct"]
                self.assertEqual(ranks, sorted(ranks), "what is sure before what nobody decided, and the gravest first in each of them")
                self.assertEqual({(x["statement"]["occurrence"], x["question"]) for x in work["items"] if x["kind"] == "recheck"}, {(x["id"], x["question"]) for x in console["questions"] if x["kind"] == "recheck"})
                for ident, *_ in expected:
                    self.assertIn(ident, json.dumps(self.ask("explain", state, id=ident)), "a name from the job can be looked up")

    def test_a_source_that_is_gone_is_no_success_in_any_way(self):
        self.git("repo", "rm", "-q", "-r", "product")
        self.commit("repo")
        shown = [self.run_json("change", "check", "project.toml", "--repository", self.repo, "--base", "main", *more, code=3) for more in ((), ("--state-dir", self.state), ("--gate-only",))]
        code, summary = self.job("main")
        self.assertEqual(code, 3, self.said)
        self.assertIn("This check is incomplete", summary)
        for answer in shown:
            self.assertEqual((answer["completeness"], [x["id"] for x in answer["result"]["questions"] if x["kind"] == "gap"]), ("partial", ["source:product"]))
        found = self.tell("impact", self.state)
        self.assertEqual((found["completeness"], {x["source"] for x in found["diagnostics"]}), ("partial", {"product"}))
        self.cli("watch", self.config, "--state-dir", self.state, code=3)
        self.assertEqual(self.tell("next", self.state)["result"]["kinds"], {}, "what cannot be read is not wrong")

    def test_nothing_is_found_twice(self):
        for edit in (KEPT, DAYS, ENGLISH):
            self.edit(*edit)
        self.commit("repo")
        result = self.check("--base", "main")
        told = [x["finding"] for name in ("new", "changed", "settled") for x in result[name]]
        self.assertEqual(self.found(self.check("--base", "main", "--state-dir", self.state)["new"]), self.found(result["new"]))
        self.assertEqual((len(told), len(set(told))), (4, 4))
        self.cli("watch", self.config, "--state-dir", self.state, code=None)
        first = self.files(self.state)
        for _ in range(2):
            self.job("main")
            again = self.check("--base", "main", "--state-dir", self.state)
            self.assertEqual(self.found(again["new"]), self.found(result["new"]), "compared with the base, whatever the workspace knows already")
            self.ask("impact", self.state)
        self.assertEqual(self.files(self.state), first)
        self.assertEqual(sorted(p["finding"] for x in self.ask("next", self.state, limit=10)["items"] if x["kind"] == "correct" for p in x["places"]), sorted(told))

    def test_a_change_with_many_problems_gives_one_short_comment(self):
        count = 60
        self.git("repo", "checkout", "-q", "main")
        rows = [f"Rule {n} allows {n + 100} files." for n in range(count)]
        (self.repo / "guide" / "en" / "rules.md").write_text("# Rules\n\n" + "\n\n".join(rows) + "\n", encoding="utf-8", newline="\n")
        (self.repo / "guide" / "ar" / "rules.md").write_text("# قواعد\n\n" + "\n\n".join(f"القاعدة {n} تسمح بـ {n + 100} ملف." for n in range(count)) + "\n", encoding="utf-8", newline="\n")
        product, claims = self.repo / "product" / "limits.toml", self.repo / "claims.toml"
        product.write_text(product.read_text(encoding="utf-8") + "\n[rules]\n" + "".join(f"r{n} = {n + 100}\n" for n in range(count)), encoding="utf-8", newline="\n")
        claims.write_text(claims.read_text(encoding="utf-8") + "".join(
            f'\n[[selectors]]\nid = "r{n}"\nsource = "product"\npath = "limits.toml"\nkey = "rules.r{n}"\n\n[[claims]]\nid = "r{n}"\ntext = "{row}"\nsubject = "rules.r{n}"\noperator = "eq"\nvalue = {n + 100}\nquestion = "behavior"\n'
            f'evidence = ["r{n}"]\n\n[[claims.occurrences]]\nsource = "guide"\npath = "en/rules.md"\n' for n, row in enumerate(rows)), encoding="utf-8", newline="\n")
        self.commit("repo", "rules")
        self.git("repo", "checkout", "-q", "-B", "feature")
        text = product.read_text(encoding="utf-8")
        for n in range(count):
            text = text.replace(f"r{n} = {n + 100}\n", f"r{n} = {n + 900}\n")
        product.write_text(text, encoding="utf-8", newline="\n")
        head = self.commit("repo")
        code, summary = self.job("main")
        self.assertEqual(code, 0, self.said)
        self.assertIn(f"**New problems:** {count}\n", summary)
        self.assertEqual(sum(f"Rule {n} allows" in summary for n in range(count)), 10)
        self.assertLess(len(summary), BIGGEST)

        def decide(*rows: dict) -> dict:
            return self.run_json("change", "comment", self.base / "result", "--comments", self.write("comments.json", json.dumps(rows)), "--author", "bot", "--head", head)["result"]
        self.assertEqual(decide()["action"], "create")
        note = (self.base / "result" / "comment.en.md").read_text(encoding="utf-8")
        for _ in range(2):  # The service tells the same change twice.
            self.job("main")
            self.assertEqual(decide({"id": 1, "body": note, "user": {"login": "bot"}})["action"], "none")

    def test_nobody_gets_a_right_from_the_result(self):
        """No way records a decision, changes a source, or opens a connection."""
        for edit in (KEPT, ENGLISH):
            self.edit(*edit)
        self.commit("repo")
        with patch.object(socket, "socket", side_effect=AssertionError("a connection was opened")), chdir(self.base):
            self.check("--base", "main", "--output", self.base / "out")
        self.cli("watch", self.config, "--state-dir", self.state, code=None)
        before = self.files(self.repo, self.state)
        for item in self.ask("next", self.state, limit=10)["items"]:
            for command in item["commands"]:
                self.assertRegex(command, r" --actor NAME$", "every step that records something names a person")
        for name in ("review", "fix", "baseline", "watch", "change"):
            answer = self.refused_by_the_server(name)
            self.assertIn("error", answer)
        self.assertEqual(self.files(self.repo, self.state), before)

    def refused_by_the_server(self, name: str) -> dict:
        caught = []
        with patch.object(agent, "serve", lambda run, **options: caught.append(run)):
            cli.main(["agent", "serve", str(self.config), "--state-dir", str(self.state)])
        return clients.Talk(caught[0]).call(name)


if __name__ == "__main__":
    unittest.main()
