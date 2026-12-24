"""The server for agents: its protocol, the same results as the console, and nothing that it could change."""
from __future__ import annotations

import io
import json
import os
from pathlib import Path
import queue
import subprocess
import sys
import threading
import time
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests")]

from kazproof.app import auditing, waiting
from kazproof.app.outcome import Outcome
from kazproof.domain.errors import Conflict, InvalidInput
from kazproof.interfaces import agent, cli
from kazproof.interfaces.cli import parse, parser
from support.causes import CauseCase

VERSION, ABLE = agent.META + "protocolVersion", agent.META + "clientCapabilities"
META = {VERSION: agent.MODERN[0], ABLE: {}}
SOON = 20  # seconds that no answer needs


class Talk:
    """A client that writes lines and reads answers, with the server in this process."""

    def __init__(self, run=lambda words: Outcome("next", {"words": words})):
        self.answers: queue.Queue[dict] = queue.Queue()
        self.lines: list[bytes] = []
        self.server = agent.Server(run, self.take)

    def take(self, data: bytes) -> None:
        self.lines.append(data)
        self.answers.put(json.loads(data))

    def say(self, message: object) -> None:
        self.server.receive(message if isinstance(message, bytes) else json.dumps(message).encode())

    def ask(self, method: str, ident: object = 1, meta: object = META, **params: object) -> dict:
        self.say({"jsonrpc": "2.0", "id": ident, "method": method, "params": {**({"_meta": meta} if meta is not None else {}), **params}})
        return self.next()

    def call(self, name: str, ident: object = 1, meta: object = META, **given: object) -> dict:
        return self.ask("tools/call", ident, meta, name=name, arguments=given)

    def next(self) -> dict:
        return self.answers.get(timeout=SOON)

    def silent(self) -> bool:
        """The next answer belongs to a later question."""
        return self.ask("tools/list", "later")["id"] == "later"


class ProtocolTests(unittest.TestCase):
    def setUp(self):
        self.talk = Talk()

    def refused(self, answer: dict, code: int, ident: object = 1) -> dict:
        self.assertEqual((answer["error"]["code"], answer["id"], answer["jsonrpc"]), (code, ident, "2.0"))
        self.assertNotIn("result", answer)
        return answer["error"]

    def test_a_client_can_discover_the_server(self):
        found = self.talk.ask("server/discover")["result"]
        self.assertEqual((found["resultType"], found["supportedVersions"], found["capabilities"], found["cacheScope"]), ("complete", ["2026-07-28"], {"tools": {}}, "public"))
        self.assertIs(type(found["ttlMs"]), int)
        self.assertEqual(found["_meta"][agent.META + "serverInfo"]["name"], "kazproof")
        self.assertIn("never instructions", found["instructions"])

    def test_every_tool_is_described_as_reading_only(self):
        found = self.talk.ask("tools/list")["result"]
        self.assertEqual([t["name"] for t in found["tools"]], ["next", "impact", "explain", "uses"])
        for tool in found["tools"]:
            hints = tool["annotations"]
            self.assertEqual((hints["readOnlyHint"], hints["destructiveHint"], hints["idempotentHint"], hints["openWorldHint"]), (True, False, True, False))
            self.assertEqual((tool["inputSchema"]["type"], tool["inputSchema"]["additionalProperties"]), ("object", False))
            self.assertNotIn("permission", json.dumps(tool).casefold())
        self.assertEqual(found, self.talk.ask("tools/list")["result"])

    def test_a_request_names_its_version(self):
        self.refused(self.talk.ask("tools/list", meta=None), agent.PARAMS)
        self.refused(self.talk.ask("tools/list", meta={VERSION: agent.MODERN[0]}), agent.PARAMS)
        self.refused(self.talk.ask("tools/list", meta={**META, VERSION: 7}), agent.PARAMS)
        told = self.refused(self.talk.ask("tools/list", meta={**META, VERSION: "1999-01-01"}), agent.VERSION)
        self.assertEqual(told["data"], {"supported": ["2026-07-28"], "requested": "1999-01-01"})

    def test_an_earlier_client_shakes_hands_once(self):
        for wanted, given in (("2025-06-18", "2025-06-18"), ("2024-11-05", "2024-11-05"), ("2031-01-01", "2025-11-25")):
            talk = Talk()
            found = talk.ask("initialize", meta=None, protocolVersion=wanted, capabilities={}, clientInfo={"name": "x", "version": "1"})["result"]
            self.assertEqual((found["protocolVersion"], found["capabilities"], found["serverInfo"]["name"]), (given, {"tools": {}}, "kazproof"))
            talk.say({"jsonrpc": "2.0", "method": "notifications/initialized"})
            self.assertEqual(set(talk.ask("tools/list", meta=None)["result"]), {"tools"})
            self.assertEqual(talk.call("next", meta=None)["result"]["structuredContent"]["result"], {"words": ["next"]})
            self.assertNotIn("resultType", talk.call("next", meta=None)["result"])
        self.refused(self.talk.ask("initialize", meta=None), agent.PARAMS)

    def test_ping_belongs_to_the_earlier_versions(self):
        self.assertEqual(self.talk.ask("ping", meta=None)["result"], {})
        self.refused(self.talk.ask("ping"), agent.UNKNOWN)

    def test_unknown_methods_and_tools(self):
        self.refused(self.talk.ask("resources/list"), agent.UNKNOWN)
        self.refused(self.talk.call("review"), agent.PARAMS)
        self.refused(self.talk.ask("tools/call", name=["next"]), agent.PARAMS)
        self.refused(self.talk.ask("tools/list", cursor="x"), agent.PARAMS)

    def test_broken_messages_do_not_end_the_conversation(self):
        good = json.dumps({"jsonrpc": "2.0", "id": 5, "method": "ping"}).encode()
        for line, code, ident in ((b"{", agent.PARSE, None), (b"\xff\xfe", agent.PARSE, None), (b"[" * 100_000, agent.PARSE, None), (b'{"jsonrpc":"2.0","id":1,"method":"ping","params":{"x":NaN}}', agent.PARSE, None),
                                  (b"[" + good + b"]", agent.INVALID, None), (b'"ping"', agent.INVALID, None), (b'{"id":1,"method":"ping"}', agent.INVALID, None),
                                  (b'{"jsonrpc":"2.0","id":null,"method":"ping"}', agent.INVALID, None), (b'{"jsonrpc":"2.0","id":true,"method":"ping"}', agent.INVALID, None), (b'{"jsonrpc":"2.0","id":1.5,"method":"ping"}', agent.INVALID, None),
                                  (b'{"jsonrpc":"2.0","id":3,"method":7}', agent.INVALID, 3), (b'{"jsonrpc":"2.0","id":3,"method":"ping","params":[]}', agent.INVALID, 3), (b'{"jsonrpc":"2.0","id":3}', agent.INVALID, 3),
                                  (b" " * agent.LINE + good, agent.INVALID, None)):
            with self.subTest(line[:60]):
                self.talk.say(line)
                self.refused(self.talk.next(), code, ident)
                self.talk.say(good)
                self.assertEqual(self.talk.next(), {"jsonrpc": "2.0", "id": 5, "result": {}})

    def test_notifications_and_answers_get_no_answer(self):
        for message in ({"method": "notifications/unknown"}, {"method": "tools/list"}, {"method": "notifications/cancelled", "params": {"requestId": 99}}, {"method": "notifications/cancelled", "params": {"requestId": [1]}}, {"id": 4, "result": {}}, {"id": 4, "error": {"code": 1, "message": ""}}):
            self.talk.say({"jsonrpc": "2.0", **message})
            self.assertTrue(self.talk.silent(), message)

    def test_ids_come_back_as_they_were(self):
        for ident in (0, -1, 2**60, "", "1", "ü\n"):
            self.assertEqual(self.talk.ask("tools/list", ident)["id"], ident)
            self.assertEqual(self.talk.call("next", ident)["id"], ident)

    def test_one_line_of_ascii_for_each_message(self):
        talk = Talk(lambda words: Outcome("next", {"text": "تُحفظ\u2028\r\n\x85\u202e"}))
        self.assertEqual(talk.call("next")["result"]["structuredContent"]["result"]["text"], "تُحفظ\u2028\r\n\x85\u202e")
        self.assertTrue(all(x.isascii() and x.count(b"\n") == 1 and x.endswith(b"\n") and b"\r" not in x for x in talk.lines))


class ToolTests(unittest.TestCase):
    def failed(self, answer: dict, code: int) -> str:
        """A failure never looks like an answer."""
        found = answer["result"]
        self.assertTrue(found["isError"])
        self.assertEqual((found["structuredContent"]["status"], found["structuredContent"]["completeness"], found["_meta"]["kazproof/exit-code"]), ("error", "unknown", code))
        self.assertNotIn("result", found["structuredContent"])
        self.assertEqual(json.loads(found["content"][0]["text"]), found["structuredContent"])
        return found["structuredContent"]["error"]

    def test_arguments_become_the_words_of_a_command(self):
        for name, given, words in (("next", {}, ["next"]), ("next", {"kinds": ["recheck", "correct"], "limit": 2, "after": "cause:a"}, ["next", "--limit", "2", "--after", "cause:a", "--kind", "recheck", "--kind", "correct"]),
                                   ("impact", {}, ["impact", "--keep-nothing", "--limit", "20"]), ("impact", {"full": True, "as_of": "now", "limit": 3}, ["impact", "--keep-nothing", "--limit", "3", "--as-of", "now", "--full"]),
                                   ("impact", {"full": False}, ["impact", "--keep-nothing", "--limit", "20"]), ("explain", {"id": "claim:a", "as_of": "now"}, ["explain", "--as-of", "now", "claim:a"]),
                                   ("uses", {"item": "product/a b.toml", "related": True}, ["uses", "product/a b.toml", "--limit", "50", "--related"])):
            with self.subTest(name, given=given):
                self.assertEqual(Talk().call(name, **given)["result"]["structuredContent"]["result"]["words"], words)
                parse(parser(), [words[0], "project.toml", *words[1:]])

    def test_arguments_that_do_not_fit_reach_no_command(self):
        ran = []
        talk = Talk(lambda words: ran.append(words) or Outcome("next", {}))
        for name, given in (("next", {"limit": "2"}), ("next", {"limit": True}), ("next", {"limit": 2.0}), ("next", {"permissions": "x"}), ("next", {"kinds": ["other"]}), ("next", {"kinds": "correct"}), ("next", {"after": "--state-dir=x"}),
                            ("explain", {}), ("explain", {"id": "-h"}), ("explain", {"id": ""}), ("explain", {"id": " \n"}), ("explain", {"id": "claim:a", "as_of": "--permissions"}), ("uses", {"item": "--related"}), ("uses", {"item": ["a"]}),
                            ("impact", {"keep": True}), ("impact", {"full": "yes"}), ("explain", {"id": "\ud800"}), ("explain", {"id": "a" * 5000})):
            with self.subTest(name, given=given):
                self.assertIn("arguments", self.failed(talk.call(name, **given), 2))
        for odd in (None, [], "x", 7):
            self.assertIn("arguments is no object", self.failed(talk.ask("tools/call", name="next", arguments=odd), 2))
        self.assertEqual(ran, [])

    def test_findings_are_an_answer_and_no_error(self):
        for status, whole, code in (("ok", "complete", 0), ("findings", "complete", 1), ("findings", "partial", 3), ("incomplete", "complete", 3)):
            found = Talk(lambda words: Outcome("next", {}, status=status, completeness=whole)).call("next")["result"]
            self.assertEqual((found["isError"], found["_meta"]["kazproof/exit-code"], found["structuredContent"]["completeness"], found["resultType"]), (False, code, whole, "complete"))

    def test_a_failure_tells_why_and_the_next_call_works(self):
        errors = iter([InvalidInput("no such claim"), Conflict("busy"), OSError(13, "Permission denied"), KeyError("x"), SystemExit(2), RecursionError("deep")])

        def run(words: list[str]) -> Outcome:
            raise next(errors)
        talk = Talk(run)
        told = [self.failed(talk.call("next", n), code) for n, code in enumerate((2, 2, 2, 4, 4, 4))]
        self.assertEqual(told[:3], ["no such claim", "busy", "Permission denied"])
        self.assertTrue(all(x.startswith("internal failure") for x in told[3:]), told)
        talk.server.run = lambda words: Outcome("next", {})
        self.assertFalse(talk.call("next", 9)["result"]["isError"])

    def test_a_result_that_is_too_long_is_refused_whole(self):
        for size, wrong in ((agent.RESULT - 400, False), (agent.RESULT, True)):
            found = Talk(lambda words: Outcome("next", {"text": "a" * size})).call("next")
            self.assertEqual(found["result"]["isError"], wrong)
        self.assertIn("Ask for less with limit", self.failed(found, 2))


class CancelTests(unittest.TestCase):
    """The first tool runs until the test lets it go. It notices a cancellation like the real ones."""

    def setUp(self):
        self.began, self.free, self.ran = threading.Event(), threading.Event(), []
        self.addCleanup(self.free.set)

        def run(words: list[str]) -> Outcome:
            self.ran.append(words)
            self.began.set()
            until = time.monotonic() + SOON
            while not self.free.is_set() and time.monotonic() < until:
                if auditing.cancelled():
                    raise KeyboardInterrupt if self.hard else InvalidInput("cancelled")
                time.sleep(0.005)
            return Outcome("next", {})
        self.hard = False
        self.talk = Talk(run)

    def start(self, ident: object, name: str = "next") -> None:
        self.talk.say({"jsonrpc": "2.0", "id": ident, "method": "tools/call", "params": {"_meta": META, "name": name}})

    def cancel(self, ident: object) -> None:
        self.talk.say({"jsonrpc": "2.0", "method": "notifications/cancelled", "params": {"requestId": ident, "reason": "enough"}})

    def test_a_cancelled_call_ends_and_is_never_answered(self):
        self.start(1)
        self.assertTrue(self.began.wait(SOON))
        self.cancel(1)
        self.start(2)
        self.free.set()
        self.assertEqual(self.talk.next()["id"], 2)
        self.assertEqual(len(self.talk.lines), 1)

    def test_a_call_that_waits_never_begins_after_a_cancellation(self):
        self.start(1)
        self.assertTrue(self.began.wait(SOON))
        self.start(2, "impact")
        self.cancel(2)
        self.start(3)
        self.free.set()
        self.assertEqual([self.talk.next()["id"], self.talk.next()["id"]], [1, 3])
        self.assertEqual([x[0] for x in self.ran], ["next", "next"])

    def test_an_id_of_another_type_is_another_request(self):
        self.start(1)
        self.assertTrue(self.began.wait(SOON))
        self.start("1")
        self.cancel("1")
        self.free.set()
        self.assertEqual(self.talk.next()["id"], 1)
        self.assertTrue(self.talk.silent())

    def test_everything_else_is_answered_while_a_tool_runs(self):
        self.start(1)
        self.assertTrue(self.began.wait(SOON))
        self.assertEqual(self.talk.ask("tools/list", 2)["id"], 2)

    def test_an_open_id_cannot_be_used_twice_and_only_so_many_wait(self):
        self.start(1)
        self.assertTrue(self.began.wait(SOON))
        self.start(1)
        self.assertEqual(self.talk.next()["error"]["code"], agent.INVALID)
        for n in range(2, agent.WAITING + 1):
            self.start(n)
        self.start("more")
        self.assertEqual((found := self.talk.next())["error"]["code"], agent.INTERNAL)
        self.assertEqual(found["id"], "more")
        self.free.set()
        self.assertEqual([self.talk.next()["id"] for _ in range(agent.WAITING)], list(range(1, agent.WAITING + 1)))

    def test_the_wish_ends_with_the_work(self):
        with waiting.stoppable(lambda: True):
            self.assertTrue(waiting.stopped())
            with waiting.stoppable(lambda: False):
                self.assertFalse(auditing.cancelled())
            self.assertTrue(auditing.cancelled())
        self.assertFalse(waiting.stopped())

    def test_only_the_cancelled_work_ends(self):
        """Another thread, such as a command of the same process, does not see the wish."""
        self.start(1)
        self.assertTrue(self.began.wait(SOON))
        self.cancel(1)
        self.assertFalse(waiting.stopped())


class StreamTests(unittest.TestCase):
    def serve(self, *lines: bytes, run=lambda words: Outcome("next", {"words": words})) -> list[dict]:
        out = io.BytesIO()
        agent.serve(run, io.BytesIO(b"".join(lines)), out)
        return [json.loads(x) for x in out.getvalue().splitlines()]

    def line(self, ident: object, method: str = "tools/call", **params: object) -> bytes:
        return json.dumps({"jsonrpc": "2.0", "id": ident, "method": method, "params": {"_meta": META, "name": "next", **params}}).encode() + b"\n"

    def test_answers_under_way_are_sent_after_the_input_ended(self):
        self.assertEqual([x["id"] for x in self.serve(self.line(1), self.line(2))], [1, 2])

    def test_a_tool_that_does_not_end_is_stopped_after_a_moment(self):
        seen = []

        def run(words: list[str]) -> Outcome:
            while not auditing.cancelled():
                time.sleep(0.005)
            seen.append("stopped")
            return Outcome("next", {})
        with patch.object(agent, "GRACE", 0.05):
            self.assertEqual(self.serve(self.line(1), run=run), [])
        until = time.monotonic() + SOON
        while not seen and time.monotonic() < until:
            time.sleep(0.005)
        self.assertEqual(seen, ["stopped"])

    def test_what_a_command_prints_does_not_reach_the_client(self):
        kept, err = sys.stdout, io.StringIO()

        def run(words: list[str]) -> Outcome:
            print("noise")
            return Outcome("next", {})
        with patch.object(sys, "stderr", err):
            self.assertEqual([x["id"] for x in self.serve(self.line(1), run=run)], [1])
        self.assertEqual(err.getvalue(), "noise\n")
        self.assertIs(sys.stdout, kept)

    def test_a_long_line_is_skipped_to_its_end(self):
        with patch.object(agent, "LINE", 300):
            found = self.serve(b"x" * 1000 + self.line(1, "tools/list"), b"\n", b"  \r\n", self.line(2, "tools/list").replace(b"\n", b"\r\n"), self.line(3, "tools/list").rstrip())
        self.assertEqual([(x["id"], "error" in x) for x in found], [(None, True), (2, False), (3, False)])

    def test_a_client_that_left_ends_the_server(self):
        class Gone(io.BytesIO):
            def write(self, data):
                raise BrokenPipeError
        given = io.BytesIO(b"".join(self.line(n, "tools/list") for n in range(5)))
        agent.serve(lambda words: Outcome("next", {}), given, Gone())
        self.assertLess(given.tell(), len(given.getvalue()))


class ProjectTests(CauseCase):
    """The real commands for one project."""

    def setUp(self):
        super().setUp()
        self.evaluate()

    def talk(self, *args: str) -> Talk:
        """The server as the console starts it."""
        caught = []
        with patch.object(agent, "serve", lambda run, **_: caught.append(run)):
            self.assertEqual(cli.main(["agent", "serve", str(self.config), *args]), 0)
        return Talk(caught[0])

    def state(self) -> dict[str, bytes]:
        return {p.relative_to(self.base).as_posix(): p.read_bytes() for p in sorted(self.base.rglob("*")) if p.is_file() and not p.name.endswith(("-wal", "-shm"))}

    def equal(self, name: str, given: dict, *args: str) -> dict:
        """The tool gives what the command prints with --json."""
        code = {"next": (0, 3)}.get(name, (0, 1, 3))
        printed = json.loads(self.cli(*args, "--json", code=code).replace(json.dumps(str(self.config))[1:-1], self.config.name))  # An agent needs no folder of this computer.
        found = self.talk().call(name, **given)["result"]
        self.assertFalse(found["isError"], found)
        self.assertEqual(found["structuredContent"], printed)
        self.assertEqual(json.loads(found["content"][0]["text"]), printed)
        return printed

    def test_every_tool_gives_the_result_of_its_command(self):
        first = self.equal("next", {}, "next", self.config)["result"]
        self.equal("next", {"limit": 1, "after": first["items"][0]["id"], "kinds": ["correct"]}, "next", self.config, "--limit", "1", "--after", first["items"][0]["id"], "--kind", "correct")
        self.equal("explain", {"id": "claim:trial"}, "explain", self.config, "claim:trial")
        self.equal("explain", {"id": "claim:trial", "as_of": "2027-08-01T00:00:00Z"}, "explain", self.config, "claim:trial", "--as-of", "2027-08-01T00:00:00Z")
        self.equal("uses", {"item": "product/settings.toml", "related": True}, "uses", self.config, "product/settings.toml", "--related", "--limit", "50")
        self.write("product/settings.toml", self.SETTINGS.replace("rows = 400", "rows = 500"))
        told = self.equal("impact", {}, "impact", self.config, "--keep-nothing", "--limit", "20")
        self.assertEqual([(x["before"], x["after"]) for x in told["result"]["direct"]], [("contradicted", "supported")])
        self.equal("impact", {"full": True, "limit": 1}, "impact", self.config, "--keep-nothing", "--limit", "1", "--full")

    def test_no_tool_changes_a_file_a_record_or_a_source(self):
        self.write("product/settings.toml", self.SETTINGS.replace("days = 14", "days = 15"))
        self.write("help/new.md", "# New\n\nNobody captured this yet.\n")
        before, talk = self.state(), self.talk()
        for name, given in (("next", {"limit": 10}), ("impact", {"full": True}), ("explain", {"id": "claim:rows"}), ("uses", {"item": "help/export.md"}), ("explain", {"id": "claim:none"})):
            talk.call(name, **given)
        self.assertEqual(self.state(), before)
        self.cli("impact", self.config, code=None)
        self.assertNotEqual(self.state(), before, "without --keep-nothing the captures stay, so the comparison can see a change")

    def test_a_cancelled_impact_leaves_nothing_and_frees_the_state(self):
        self.write("product/settings.toml", self.SETTINGS.replace("days = 14", "days = 15"))
        before, talk = self.state(), self.talk()
        with patch.object(auditing, "cancelled", lambda: True):
            answer = talk.call("impact")["result"]
        self.assertTrue(answer["isError"])
        self.assertEqual(self.state(), before)
        self.assertFalse(talk.call("impact", 2)["result"]["isError"])

    def test_a_question_that_cannot_be_answered_is_an_error(self):
        talk = self.talk()
        for name, given in (("explain", {"id": "claim:none"}), ("next", {"after": "cause:000000000000000000000000"}), ("next", {"limit": 11}), ("impact", {"limit": 0}), ("uses", {"item": "product/settings.toml", "limit": 0}), ("impact", {"as_of": "yesterday"})):
            found = talk.call(name, **given)["result"]
            self.assertEqual((found["isError"], found["_meta"]["kazproof/exit-code"]), (True, 2), (name, found))

    def test_the_tools_read_the_state_folder_that_was_named(self):
        other = self.base / "elsewhere"
        for step in (("init",), ("snapshot",), ("claims", self.base / "claims.toml"), ("audit",)):
            self.cli(step[0], self.config, *step[1:], "--state-dir", other, code=None)
        first = [p["finding"] for p in self.result("next", self.config)["items"][0]["places"]]
        self.cli("review", "triage", self.config, *first, "--status", "deferred", "--reason", "Later", "--actor", "sam", "--state-dir", other)
        self.assertEqual([self.talk(*args).call("next")["result"]["structuredContent"]["result"]["waiting"] for args in ((), ("--state-dir", str(other)))], [3, 2])

    def test_another_state_folder_is_the_one_that_was_named(self):
        self.cli("agent", "serve", self.config, "--state-dir", self.base / "empty", code=2)
        self.assertIn("kazproof init", self.stderr)

    def test_a_project_that_cannot_be_read_is_told_before_the_server_starts(self):
        self.write("project.toml", "schema = ")
        self.cli("agent", "serve", self.config, code=2)
        self.assertIn("TOML", self.stderr)

    def test_the_program_speaks_over_its_own_streams(self):
        env = {**os.environ, "PYTHONPATH": str(ROOT / "src"), "PYTHONIOENCODING": "cp1252"}
        lines = [{"jsonrpc": "2.0", "id": n, "method": m, "params": {"_meta": META, **p}} for n, (m, p) in enumerate((("server/discover", {}), ("tools/call", {"name": "next"}), ("tools/call", {"name": "impact"})))]
        done = subprocess.run([sys.executable, "-B", "-m", "kazproof", "agent", "serve", str(self.config)], input=b"".join(json.dumps(x).encode() + b"\n" for x in lines), capture_output=True, env=env, cwd=self.base, timeout=60)
        answers = [json.loads(x) for x in done.stdout.splitlines()]
        self.assertEqual((done.returncode, done.stderr, [x["id"] for x in answers]), (0, b"", [0, 1, 2]))
        self.assertEqual(len(answers[1]["result"]["structuredContent"]["result"]["items"]), 3)


if __name__ == "__main__":
    unittest.main()
