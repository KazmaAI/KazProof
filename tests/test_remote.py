"""The connection to a model, tested against an invented service on this computer. No real service was ever asked."""
from __future__ import annotations

import json
import os
from pathlib import Path
import sys
import threading
import time
import unittest
from unittest.mock import MagicMock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests")]

from kazproof.assist import tasks
from kazproof.assist.contract import Request
from kazproof.assist.dialects import Chat, Messages
from kazproof.assist.remote import Remote
from kazproof.domain.errors import InvalidInput
from support.models import AssistCase, verdict
from support.web import Web, moved

KEY = "very-private-key"
JSON = {"Content-Type": "application/json"}


def message(text: str, why: str = "end_turn") -> bytes:
    return json.dumps({"model": "invented-1", "stop_reason": why, "content": [{"type": "text", "text": text}], "usage": {"input_tokens": 50, "output_tokens": 9}}).encode("utf-8")


class RemoteTests(unittest.TestCase):
    ASK = Request("judge", "Judge.", '{"x": "ب"}', tasks.VERDICT, 500)

    def setUp(self):
        self.web = Web({})
        self.addCleanup(self.web.close)
        keys = patch.dict(os.environ, {"MODEL_KEY": KEY})
        keys.start()
        self.addCleanup(keys.stop)

    def remote(self, *, dialect=None, **changes) -> Remote:
        return Remote(dialect or Messages("m"), self.web.address + "/v1/messages", **{"key": "MODEL_KEY", "private": True, "seconds": 20, **changes})

    def ask(self, found, **changes):
        self.web.pages["/v1/messages"] = found
        return self.remote(**changes).ask(self.ASK)

    def test_an_answer(self):
        reply = self.ask((200, JSON, message("{}")))
        self.assertEqual((reply.status, reply.text, reply.model, reply.input_tokens, reply.output_tokens, reply.free), ("answered", "{}", "invented-1", 50, 9, False))
        path, headers = self.web.requests[0]
        self.assertEqual((path, headers["x-api-key"], headers["anthropic-version"], headers["content-type"]), ("/v1/messages", KEY, "2026-10-21", "application/json"))
        self.assertTrue(headers["user-agent"].startswith("KazProof"))
        self.assertEqual(json.loads(self.web.bodies[0]), Messages("m").body(self.ASK))
        self.assertNotIn(KEY.encode(), self.web.bodies[0])

    def test_the_other_interface(self):
        body = json.dumps({"model": "local-1", "choices": [{"finish_reason": "stop", "message": {"content": "{}"}}], "usage": {"prompt_tokens": 5, "completion_tokens": 2}})
        reply = self.ask((200, JSON, body), dialect=Chat("m"), key="")
        self.assertEqual((reply.status, reply.input_tokens), ("answered", 5))
        self.assertNotIn("authorization", self.web.requests[0][1])

    def test_what_a_service_refuses(self):
        for status, expected, free, final in ((400, "failed", True, True), (401, "failed", True, True), (402, "failed", True, True), (403, "failed", True, True), (404, "failed", True, True), (413, "failed", True, True), (418, "failed", True, True),
                                              (429, "busy", True, False), (529, "busy", True, False), (503, "busy", True, False), (500, "failed", False, False), (504, "failed", False, False)):
            with self.subTest(status):
                reply = self.ask((status, JSON, b'{"type": "error"}'))
                self.assertEqual((reply.status, reply.free, reply.final), (expected, free, final))
        self.assertEqual(self.ask((429, {**JSON, "Retry-After": "12"}, b"{}")).wait, 12)
        self.assertEqual([self.ask((429, {**JSON, "Retry-After": x}, b"{}")).wait for x in ("Wed, 21 Oct 2027 07:28:00 GMT", "-5", "99999999999")], [1, 1, 1])

    def test_no_other_address_gets_the_text(self):
        other = Web({"/take": (200, JSON, message("{}"))})
        self.addCleanup(other.close)
        for status in (301, 302, 307, 308):
            reply = self.ask(moved(other.address + "/take", status))
            self.assertEqual((reply.status, reply.final), ("failed", True))
            self.assertIn("another address", reply.detail)
        self.assertEqual(other.requests, [])

    def test_a_private_address_needs_a_permission_of_its_own(self):
        """An address that leads into the own network without being allowed to gets nothing."""
        reply = self.ask((200, JSON, message("{}")), private=False)
        self.assertEqual((reply.status, reply.free, reply.final, self.web.requests), ("failed", True, True, []))

    def test_damaged_answers(self):
        for body, told in ((b"<html>", "no JSON object"), (b"[]", "no JSON object"), (b"\xff", "no JSON object"), (b"x" * (1024 * 1024 + 1), "larger than 1 MiB"), (b"{}", "no reason")):
            with self.subTest(told):
                reply = self.ask((200, JSON, body))
                self.assertEqual(reply.status, "invalid")
                self.assertIn(told, reply.detail)

        def half(handler):
            handler.send_response(200)
            handler.send_header("Content-Length", "500")
            handler.end_headers()
            handler.wfile.write(b'{"model"')
            handler.close_connection = True
        reply = self.ask(half)
        self.assertEqual((reply.status, reply.free), ("failed", False) if reply.status == "failed" else ("invalid", False))

    def silent(self, handler) -> None:
        self.release.wait(20)
        handler.close_connection = True

    def test_a_service_that_says_nothing(self):
        self.release = threading.Event()
        self.addCleanup(self.release.set)
        started = time.monotonic()
        reply = self.ask(self.silent, seconds=1)
        self.assertEqual((reply.status, reply.detail, reply.free), ("timeout", "no answer within 1 seconds", False))
        self.assertLess(time.monotonic() - started, 10)

    def test_the_connection_gives_up_by_itself(self):
        """Its own limit can end a moment before the limit for the whole answer. Both say the same."""
        self.release = threading.Event()
        self.addCleanup(self.release.set)
        with patch.object(threading, "Timer", lambda *args: MagicMock()):
            reply = self.ask(self.silent, seconds=1)
        self.assertEqual((reply.status, reply.detail, reply.free), ("timeout", "no answer within 1 seconds", False))

    def test_a_service_that_drips(self):
        """Each byte comes in time, the answer as a whole does not."""
        def drip(handler):
            handler.send_response(200)
            handler.send_header("Content-Length", "1000")
            handler.end_headers()
            for _ in range(100):
                handler.wfile.write(b" ")
                handler.wfile.flush()
                time.sleep(0.1)
        started = time.monotonic()
        self.assertEqual(self.ask(drip, seconds=1).status, "timeout")
        self.assertLess(time.monotonic() - started, 8)

    def test_it_can_be_stopped(self):
        self.release = threading.Event()
        self.addCleanup(self.release.set)
        self.web.pages["/v1/messages"] = self.silent
        remote = self.remote()
        threading.Timer(0.5, remote.stop).start()
        started = time.monotonic()
        reply = remote.ask(self.ASK)
        self.assertEqual((reply.status, reply.free), ("cancelled", False))
        self.assertLess(time.monotonic() - started, 10)
        self.assertEqual((remote.ask(self.ASK).status, len(self.web.requests)), ("cancelled", 1))

    def test_nobody_is_there(self):
        self.web.close()
        reply = self.remote().ask(self.ASK)
        self.assertEqual((reply.status, reply.free), ("failed", True))

    def test_a_key_that_is_missing_or_odd(self):
        for value, told in (("", "not set"), ("two words", "no usable key"), ("a\nb", "no usable key"), ("schlüssel", "no usable key")):
            with self.subTest(told), patch.dict(os.environ, {"MODEL_KEY": value}), self.assertRaisesRegex(InvalidInput, told) as caught:
                self.remote()
            self.assertNotIn(value or "?", str(caught.exception))


class WholeWayTests(AssistCase):
    def test_from_the_queue_to_a_service_and_back(self):
        web = Web({"/v1/chat/completions": (200, JSON, json.dumps({"model": "invented-1", "usage": {"prompt_tokens": 700, "completion_tokens": 40}, "choices": [
            {"finish_reason": "stop", "message": {"content": json.dumps(verdict("insufficient"))}}]}))})
        self.addCleanup(web.close)
        text = f'name = "service"\nkind = "chat"\nmodel = "m"\naddress = "{web.address}/v1/chat/completions"\nprivate = true\nkey = "MODEL_KEY"\nsimulated = true\nretention = "Invented."\ncost = "1"\ncurrency = "USD"\nprice_input = "1"\nprice_output = "1"\n'
        path = self.permit(text)
        self.cli("assist", "run", self.config, "--permissions", path, code=2)
        self.assertIn("MODEL_KEY, which the permission file names for the key, is not set", self.stderr)
        self.assertEqual((web.requests, self.result("assist", "usage", self.config)["requests"]), ([], []))
        with patch.dict(os.environ, {"MODEL_KEY": KEY}):
            result = self.result("assist", "run", self.config, "--permissions", path)
        self.assertEqual((result["usage"]["calls"], result["usage"]["input_tokens"], result["usage"]["cost"], {x["answer"] for x in result["proposals"]}), (2, 1400, "0.00148", {"insufficient"}))
        self.assertEqual({h["authorization"] for _, h in web.requests}, {f"Bearer {KEY}"})
        self.nowhere(KEY)

    def nowhere(self, key: str) -> None:
        found = [p for p in (self.base / ".kazproof").rglob("*") if p.is_file()]
        self.assertGreater(len(found), 5)
        for path in found:
            data = path.read_bytes()
            for spelled in (key, key.replace("/", "\\/"), key.replace("/", "\\\\/")):
                self.assertNotIn(spelled.encode(), data, path.name)

    def test_a_key_that_comes_back_is_kept_nowhere(self):
        """Not from a service, which can write it in several ways, and not from a program."""
        key = "sk/very-private+key"
        usage = {"usage": {"prompt_tokens": 7, "completion_tokens": 4}}
        told = json.dumps(verdict("insufficient", reason=f"Your key is {key}."))
        for status, body in ((200, json.dumps({**usage, "choices": [{"finish_reason": "stop", "message": {"content": told}}]}).replace("/", "\\/")), (200, json.dumps({**usage, "choices": [{"finish_reason": "stop", "message": {"content": told}}]})),
                             (200, json.dumps({**usage, "model": key, "choices": [{"finish_reason": "length", "message": {}}]})), (401, f"bad key {key}"), (500, f"bad key {key}")):
            with self.subTest(status=status, body=body[:60]):
                web = Web({"/v1/chat/completions": (status, JSON, body)})
                self.addCleanup(web.close)
                self.check_key(key, f'kind = "chat"\naddress = "{web.address}/v1/chat/completions"\nprivate = true\n')
                self.assertEqual({h["authorization"] for _, h in web.requests}, {f"Bearer {key}"})
        program = self.elsewhere / "service.py"
        for body in ('{"schema": 1, "status": "failed", "detail": "key %s was refused"}', '{"schema": 1, "status": "busy", "detail": "%s", "wait": 900}', '{"schema": 1, "status": "answered", "model": "%s", "text": "{}"}', "%s"):
            with self.subTest(body):
                program.write_text(f"import os\nprint({body!r} % os.environ['MODEL_KEY'].replace('/', chr(92) + '/'))\n", encoding="utf-8")
                self.check_key(key, f'kind = "command"\ncommand = {json.dumps([sys.executable, "-I", str(program)])}\n')

    def check_key(self, key: str, kind: str) -> None:
        path = self.permit(f'name = "service"\n{kind}model = "m"\nkey = "MODEL_KEY"\nsimulated = true\nretention = "Invented."\ncost = "1"\ncurrency = "USD"\nprice_input = "1"\nprice_output = "1"\n')
        with patch.dict(os.environ, {"MODEL_KEY": key}):
            text = self.cli("assist", "run", self.config, "--permissions", path, "--again", code=None)
        said = text + self.stderr + self.cli("assist", "list", self.config, code=None) + self.cli("assist", "usage", self.config, "--json")
        self.assertIn("the answer repeated the key, so it was thrown away", said)
        self.assertNotIn(key, said.replace("\\", ""))
        self.nowhere(key)


if __name__ == "__main__":
    unittest.main()
