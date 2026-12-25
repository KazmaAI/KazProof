"""The frame of the window: who gets an answer, what a page may ask, work that takes long, and the page in a real browser."""
from __future__ import annotations

from contextlib import redirect_stderr
import errno
import http.client
import io
import json
import os
from pathlib import Path
import re
import signal
import socket
import subprocess
import sys
import threading
import time
import tracemalloc
import unittest
from unittest import mock
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests")]

from kazproof.app.outcome import Outcome
from kazproof.app.waiting import each
from kazproof.domain.errors import Incomplete, InvalidInput
from kazproof.interfaces import cli
from kazproof.interfaces.window import home, jobs as window_jobs, server
from kazproof.interfaces.window.actions import Action, name, option
from kazproof.interfaces.window.jobs import Jobs
from kazproof.storage import store
from support.browser import CHROME, Browser, connected, free, understood
from support.causes import CauseCase
from support.project import source_toml
from support.window import WindowCase

WEB = server.WEB


class DoorTests(WindowCase):
    def test_only_this_page_gets_an_answer(self):
        own = f"127.0.0.1:{self.port}"
        for told, status in (({}, 200), ({"Origin": f"http://{own}"}, 200), ({"X_KazProof_Key": None}, 403), ({"X_KazProof_Key": "x"}, 403), ({"X_KazProof_Key": "ü"}, 403),
                             ({"Origin": "http://evil.example"}, 403), ({"Origin": "null"}, 403), ({"Host": f"localhost:{self.port}"}, 403), ({"Host": "evil.example"}, 403)):
            with self.subTest(told):
                got = self.send("POST", "/api/ask/projects.list", b"{}", **told)
                self.assertEqual(got[0], status)
                self.assertNotIn("Access-Control-Allow-Origin", got[1])
        self.assertEqual(self.send("GET", "/", Host="evil.example")[0], 403)
        self.assertEqual(self.server.server_address[0], "127.0.0.1")

    def test_the_key_is_in_no_file_and_in_no_answer(self):
        for path in ("/", *self.window.web):
            status, heads, data = self.send("GET", path, X_KazProof_Key=None)
            self.assertEqual(status, 200)
            self.assertNotIn(self.window.key.encode(), data)
            self.assertIn("default-src 'none'", heads["Content-Security-Policy"])
        other = server.Window(self.home, None)
        self.addCleanup(other.close)
        self.assertNotEqual(self.window.key, other.key)
        self.assertIn(self.window.key, self.address())
        self.assertNotIn(self.window.key, self.window.address() + self.window.address(patient=True))

    def test_no_other_file_is_served(self):
        for path in ("/../server.py", "/..%2fserver.py", "/%2e%2e/server.py", "//etc/passwd", "/pages/../../server.py", "/C:/Windows/win.ini", "/api/files/x", "/api/jobs/x", "/api/ask/projects.list", "/api/"):
            self.assertIn(self.send("GET", path)[0], (403, 404), path)

    def clean(self, answer: bytes, status: int) -> dict:
        """One whole answer that refuses, ends the connection and shows nothing of the inside."""
        head, _, body = answer.partition(b"\r\n\r\n")
        self.assertTrue(head.startswith(b"HTTP/1.1 %d " % status), answer[:300])
        for word in (b"Connection: close", b"nosniff", b"default-src 'none'", b"Content-Type: application/json"):
            self.assertIn(word, head)
        for word in (b"Traceback", b".py", b"\\", str(self.base).encode(), self.window.key.encode()):
            self.assertNotIn(word, answer)
        told = json.loads(body)
        self.assertEqual((told["ok"], told["code"]), (False, 2))
        return told

    def test_pages_from_elsewhere(self):
        """A browser says where a request comes from. Another program on this computer has the same address and another port."""
        for site, mode, target, path, status in (("same-origin", "cors", "empty", "/look.css", 200), ("none", "navigate", "document", "/", 200), ("cross-site", "navigate", "document", "/", 200),
                                                 ("cross-site", "navigate", "iframe", "/", 403), ("cross-site", "no-cors", "image", "/mark.svg", 403), ("same-site", "no-cors", "script", "/app.js", 403), ("same-site", "cors", "empty", "/api/jobs", 403)):
            with self.subTest(site=site, path=path):
                self.assertEqual(self.send("GET", path, Sec_Fetch_Site=site, Sec_Fetch_Mode=mode, Sec_Fetch_Dest=target)[0], status)
        self.assertEqual(self.send("POST", "/api/ask/projects.list", b"{}", Sec_Fetch_Site="same-site")[0], 403)

    def test_requests_that_can_be_read_in_two_ways(self):
        """What one reader takes for the end of a request is another request for the other one."""
        second = self.head("GET", "/api/jobs")
        size = f"Content-Length: {len(second)}"
        for told, request in {
            "a question with a body": self.head("GET", "/", size) + second,
            "HEAD with a body": self.head("HEAD", "/", size),
            "in parts": self.head("POST", "/api/ask/projects.list", "Transfer-Encoding: chunked") + b"0\r\n\r\n" + second,
            "both lengths": self.head("POST", "/api/ask/projects.list", size, "Transfer-Encoding: chunked") + second,
            "two lengths": self.head("POST", "/api/ask/projects.list", "Content-Length: 2", size) + b"{}" + second,
            "two hosts": self.head("GET", "/", "Host: evil.example"),
            "two keys": self.head("GET", "/", "X-KazProof-Key: x"),
            "two origins": self.head("GET", "/", f"Origin: http://127.0.0.1:{self.port}", "Origin: http://evil.example"),
            "a line without a name": self.head("GET", "/", "nonsense", size) + second,
            "a gap before the colon": self.head("GET", "/", f"Content-Length : {len(second)}") + second,
            "a folded line": self.head("GET", "/", "X-A: 1", f" {size}") + second,
            "a lone return": self.head("GET", "/", f"X-A: 1\r{size}") + second,
            "a message of several parts": self.head("POST", "/api/ask/projects.list", "Content-Type: multipart/form-data") + second,
            "no version": b"GET /\r\n\r\n",
            "nonsense": b"\x16\x03\x01\x02\x00\x01\r\n\r\n", "no words": b"a b c d\r\n\r\n",
        }.items():
            with self.subTest(told):
                answer = self.raw(request)
                self.assertEqual(answer.count(b"HTTP/1.1 "), 1)
                if told.startswith("HEAD"):
                    self.assertTrue(answer.startswith(b"HTTP/1.1 400 ") and answer.endswith(b"\r\n\r\n"))
                else:
                    self.clean(answer, 400)
        self.assertEqual(self.raw(self.head("GET", "/api/jobs") + self.head("GET", "/api/jobs", "Connection: close")).count(b"HTTP/1.1 200"), 2)  # Two whole requests are two requests.

    def test_lengths(self):
        for length in ("-1", "+2", "2_0", "1e3", "٢", "0x2", "", "9" * 5000, "4000001"):
            with self.subTest(length[:20]):
                self.clean(self.raw(self.head("POST", "/api/ask/projects.list", f"Content-Length: {length}".encode().decode("latin-1")) + b"{}"), 413)
        self.assertIn("cut off", self.clean(self.raw(self.head("POST", "/api/ask/projects.list", "Content-Length: 50") + b"{}"), 400)["error"])

    def test_the_answer_reaches_a_caller_who_is_still_sending(self):
        many = b"x" * 5_000_000
        self.clean(self.raw(self.head("POST", "/api/ask/projects.list", f"Content-Length: {len(many)}") + many), 413)
        self.clean(self.raw(self.head("POST", "/api/ask/projects.list", "Origin: http://evil.example", f"Content-Length: {len(many)}") + many), 403)

    def test_asking_before_sending(self):
        body = b"{}"
        asked = self.head("POST", "/api/ask/projects.list", "Content-Length: 2", "Expect: 100-continue", "Connection: close")
        self.assertRegex(self.raw(asked, body), rb"^HTTP/1.1 100 Continue\r\n\r\nHTTP/1.1 200 ")
        self.assertNotIn(b"100 Continue", self.raw(asked.replace(self.window.key.encode(), b"x"), body))

    def test_large_heads(self):
        self.clean(self.raw(b"GET /" + b"a" * 70_000 + b" HTTP/1.1\r\n\r\n"), 414)
        self.clean(self.raw(self.head("GET", "/", "X-A: " + "a" * 70_000)), 431)
        self.clean(self.raw(self.head("GET", "/", *(f"X-{n}: 1" for n in range(200)))), 431)
        self.clean(self.raw(b"GET / HTTP/2.0\r\n\r\n"), 505)

    def test_a_refusal_has_a_head_with_every_python(self):
        """Some releases of Python refuse a request under the name of the oldest version, whose answers have no head."""
        def refuse(handler):
            handler.command, handler.request_version, handler.requestline = None, "HTTP/0.9", "GET / HTTP/2.0"
            handler.send_error(505)
            return False
        with patch.object(server.BaseHTTPRequestHandler, "parse_request", refuse):
            self.clean(self.raw(b"GET / HTTP/2.0\r\n\r\n"), 505)

    def test_other_methods(self):
        for method in ("OPTIONS", "PUT", "DELETE", "PATCH", "TRACE", "CONNECT", "BREW"):
            answer = self.raw(self.head(method, "/api/ask/projects.list", "Origin: http://evil.example", "Access-Control-Request-Method: POST"))
            self.clean(answer, 405)
            self.assertIn(b"Allow: GET, HEAD, POST", answer)
            self.assertNotIn(b"Access-Control-Allow", answer)
        for path in ("/", "/app.js", "/nothing", "/api/jobs"):
            asked, got = self.send("HEAD", path), self.send("GET", path)
            self.assertEqual((asked[0], asked[2], asked[1]["Content-Length"]), (got[0], b"", got[1]["Content-Length"]), path)

    def test_slow_callers(self):
        with patch.multiple(server, IDLE=0.3, HEAD=0.3, READ=0.3):
            began = time.monotonic()
            self.assertEqual(self.raw(b"", more=True), b"")
            self.clean(self.raw(b"GET / HTTP/1.1\r\nHost: x\r\n", more=True), 408)
            self.clean(self.raw(self.head("POST", "/api/ask/projects.list", "Content-Length: 2") + b"{", more=True), 408)
            with connected(self.port, 10) as line:  # one letter after the other does not help
                line.sendall(b"GET / HTTP/1.1\r\nX-A: ")
                with self.assertRaises(OSError):
                    while time.monotonic() - began < 20:
                        line.sendall(b"a")
                        time.sleep(0.05)
            self.assertLess(time.monotonic() - began, 15)

    def until(self, true, seconds: float = 60) -> None:
        end = time.monotonic() + seconds
        while not true():
            self.assertLess(time.monotonic(), end, "never true")
            time.sleep(0.005)

    @patch.object(server, "IDLE", 600.0)
    @patch.object(server, "HEAD", 600.0)
    def test_many_connections(self):
        busy = lambda: sum(x.busy for x in list(self.server.lines.values()))  # noqa: E731
        before = threading.active_count()
        page = http.client.HTTPConnection("127.0.0.1", self.port, timeout=60)  # The connection of a page that is open already.
        self.addCleanup(page.close)

        def ask() -> int:
            page.request("POST", "/api/ask/projects.list", b"{}", {"X-KazProof-Key": self.window.key})
            answer = page.getresponse()
            answer.read()
            return answer.status
        self.assertEqual(ask(), 200)
        kept = page.sock
        lines = [connected(self.port, 60) for _ in range(150)]
        try:
            for _ in range(3):  # Connections that say nothing make room.
                self.assertEqual(self.send("POST", "/api/ask/projects.list", b"{}")[0], 200)
            self.assertLessEqual(len(self.server.lines), server.LINES)
            for n in range(server.STRANGERS):  # And now all of them are in the middle of a request, and none of them runs out of time.
                lines.append(connected(self.port, 60))
                lines[-1].sendall(b"GET / HTTP/1.1\r\n")
                self.until(lambda n=n: busy() > n)
            for _ in range(3):  # Whoever has no key cannot keep the person out with requests that never end.
                self.assertEqual(self.send("POST", "/api/ask/projects.list", b"{}")[0], 200)
            self.assertEqual(ask(), 200)
            self.assertIs(page.sock, kept)  # It was never interrupted.
            self.assertGreaterEqual(busy(), server.STRANGERS - 3)
            self.assertLessEqual(len(self.server.lines), server.LINES)
            self.until(lambda: threading.active_count() - before <= server.LINES, 20)  # Whoever lost its place costs nothing any more, although it is still there.
        finally:
            for line in (page, *lines):
                line.close()
        self.until(lambda: not self.server.lines)
        self.assertEqual(self.send("GET", "/")[0], 200)

    def test_all_places_in_use_by_the_page(self):
        """Whoever knows the key is never interrupted. The next one is told to come back."""
        begun, go = threading.Semaphore(0), threading.Event()
        self.window.actions["wait"] = Action("wait", "", {}, lambda *_: (begun.release(), go.wait(60)) and {})
        lines = []
        try:
            for _ in range(server.LINES):
                lines.append(connected(self.port, 60))
                lines[-1].sendall(self.head("POST", "/api/ask/wait", "Content-Length: 2", "Connection: close") + b"{}")
                self.assertTrue(begun.acquire(timeout=60))
            answer = self.raw(self.head("GET", "/"))
            self.assertTrue(answer.startswith(b"HTTP/1.1 503 ") and b"try again" in answer, answer)
            go.set()
            for line in lines:
                self.assertTrue(line.recv(1 << 16).startswith(b"HTTP/1.1 200 "))
        finally:
            go.set()
            for line in lines:
                line.close()

    def test_deep_and_strange_json(self):
        for body in (b"[" * 3_000_000, b'{"a":' * 500_000, b'{"project": "a", "project": "b"}', b'{"a": NaN}', b"1" * 100_000, b"\xff\xfe", b"\xef\xbb\xbf{}", b"{} {}"):
            with self.subTest(body[:20]):
                told = json.loads(self.send("POST", "/api/ask/projects.list", body)[2])
                self.assertEqual((told["ok"], told["code"]), (False, 2))
        self.assertIn("half of a sign", self.ask("projects.open", ok=False, path="C:/\ud800.toml")["error"])

    def test_a_defect_tells_a_stranger_nothing(self):
        self.window.web["/gone.js"] = self.base / "gone.js"
        with redirect_stderr(io.StringIO()) as said:
            status, _, data = self.send("GET", "/gone.js", X_KazProof_Key=None)
        self.assertEqual((status, json.loads(data)["error"], said.getvalue()), (500, "this did not work", ""))
        self.assertIn(self.send("GET", "/gone.js")[0], (500,))

        def leaves(*_):
            raise KeyError(str(self.base))
        self.window.actions["bad"] = Action("bad", "", {}, lambda *_: {"x": Path("a")})
        self.assertEqual(self.ask("bad", ok=False)["code"], 4)  # An answer that is no JSON
        with redirect_stderr(io.StringIO()) as said, patch.object(self.window, "page", leaves):
            self.assertNotIn(str(self.base).encode(), self.send("GET", "/", X_KazProof_Key=None)[2])
        self.assertEqual(said.getvalue(), "")

    def test_the_address_belongs_to_one_program(self):
        self.assertRaises(OSError, server.listen, self.window, self.port)
        with socket.socket() as other:
            other.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            self.assertRaises(OSError, other.bind, ("127.0.0.1", self.port))
        with patch.object(socket, "getfqdn", side_effect=AssertionError("asks the network")):
            server.listen(self.window).server_close()

    def test_requests_that_do_not_fit(self):
        for path, body, said in (("/api/ask/nothing", b"{}", "no action"), ("/api/ask/projects.list", b"[]", "object"), ("/api/ask/projects.list", b"{", "no JSON"), ("/api/ask/projects.list", b'{"x": 1}', "x"),
                                 ("/api/ask/projects.open", b"{}", "path"), ("/api/ask/projects.open", b'{"path": 1}', "string"), ("/api/ask/projects.open", b'{"path": "a.toml"}', "whole path"), ("/api/ask/projects.forget", b'{"project": "0"}', "not in the list")):
            told = json.loads(self.send("POST", path, body)[2])
            self.assertEqual((told["ok"], told["code"]), (False, 2))
            self.assertIn(said, told["error"])
        self.assertEqual(self.send("POST", "/api/ask/projects.list", b"", Content_Length="99999999")[0], 413)
        self.assertEqual(self.send("POST", "/api/ask/projects.list", None, Content_Length=None)[0], 413)
        for path in ("/", "/api/ask", "/api/other/x", "/api/ask/projects.list/x", "/api/jobs/x/y", "/api/ask/projects.list?x=1"):
            self.assertFalse(json.loads(self.send("POST", path, b"{}")[2])["ok"], path)

    def test_words_that_the_console_does_not_know(self):
        """The reason is an answer. It is no defect, and the words of a request are printed nowhere."""
        self.configure(source_toml("docs"))
        self.write("docs/a.md", "# A\n")
        project = self.known()
        with redirect_stderr(io.StringIO()) as said:
            for name_, given in (("review.list", {"kind": ["no<kind>"]}), ("review.list", {"state": [""]}), ("results.documents", {"states": ["conflicts"], "limit": 1, "skip": 10**30}), ("care.history", {"limit": -1})):
                told = self.call(f"/api/ask/{name_}", project=project, **given)
                self.assertNotEqual((told["ok"], told["code"]), (False, 4), told)
        self.assertEqual(said.getvalue(), "")
        self.assertIn("no<kind>", self.ask("review.list", ok=False, project=project, kind=["no<kind>"])["error"])

    def test_a_defect_is_told_and_never_a_pass(self):
        def broken(*_):
            raise KeyError("x")
        self.window.actions["bad"] = Action("bad", "", {}, broken)
        self.assertEqual(self.ask("bad", ok=False)["code"], 4)
        self.assertEqual(self.job("bad", state="failed")["code"], 4)

    def test_what_a_person_wrote_is_no_option(self):
        self.assertEqual(option("--reason", "-x --json"), "--reason=-x --json")
        for bad in ("--json", "-", "", " ", "\0project"):
            self.assertRaises(InvalidInput, name, bad)


class FileTests(WindowCase):
    def test_a_file_for_the_page(self):
        path = self.write("a.html", "<p>é</p>" * 100_000)
        token = self.window.offer(path, "Prüfung\r\nX: 1.html")
        status, heads, data = self.send("GET", f"/api/files/{token}")
        self.assertEqual((status, data), (200, path.read_bytes()))
        self.assertEqual(heads["Content-Disposition"], "attachment; filename*=UTF-8''Pr%C3%BCfung%0D%0AX%3A%201.html")
        self.assertEqual(self.send("HEAD", f"/api/files/{token}")[1]["Content-Length"], str(path.stat().st_size))
        self.assertEqual(self.send("GET", f"/api/files/{token}", X_KazProof_Key=None)[0], 403)
        path.unlink()
        self.assertEqual(self.send("GET", f"/api/files/{token}")[0], 404)

    def test_a_large_file_is_read_in_parts(self):
        path = self.base / "large.bin"
        with path.open("wb") as file:
            file.truncate(80_000_000)
        token = self.window.offer(path, "large.bin")
        tracemalloc.start()
        try:
            with connected(self.port) as line:
                line.sendall(self.head("GET", f"/api/files/{token}", "Connection: close"))
                size = 0
                while some := line.recv(1 << 20):
                    size += len(some)
            self.assertGreater(size, 80_000_000)
            self.assertLess(tracemalloc.get_traced_memory()[1], 20_000_000)
        finally:
            tracemalloc.stop()

    def test_only_so_many_files_and_only_for_a_while(self):
        path = self.write("a.txt", "a")
        first = self.window.offer(path, "a.txt")
        for _ in range(server.OFFERED):
            last = self.window.offer(path, "a.txt")
        self.assertEqual((len(self.window.files.files), self.send("GET", f"/api/files/{first}")[0], self.send("GET", f"/api/files/{last}")[0]), (server.OFFERED, 404, 200))
        self.window.files.seconds = 0
        self.assertIn("make it again", json.loads(self.send("GET", f"/api/files/{last}")[2])["error"])
        self.window.offer(path, "a.txt")
        self.assertEqual(len(self.window.files.files), 0)

    def test_a_report_in_a_frame(self):
        token = self.window.offer(self.write("a.html", "<p>one</p>"), "a.html")
        told = self.call(f"/api/files/{token}/show")
        status, heads, data = self.send("GET", told["address"], X_KazProof_Key=None, Sec_Fetch_Site="same-origin", Sec_Fetch_Dest="iframe", Sec_Fetch_Mode="navigate")
        self.assertEqual((status, data), (200, b"<p>one</p>"))
        self.assertTrue(heads["Content-Security-Policy"].startswith("sandbox; default-src 'none'"))
        self.assertNotIn("script-src", heads["Content-Security-Policy"])
        for path, more in ((told["address"], {"Sec_Fetch_Site": "cross-site"}), (told["address"], {"Host": "evil.example"}), (f"/shown/{token}/a.html", {}), ("/shown/", {}), ("/shown", {})):
            self.assertIn(self.send("GET", path, **more)[0], (403, 404), path)
        self.assertFalse(self.call("/api/files/x/show")["ok"])
        self.assertEqual(self.send("POST", f"/api/files/{token}/show", b"", X_KazProof_Key=None)[0], 403)

    def test_all_texts_of_a_language_at_once(self):
        for language in ("en", "ar"):
            told = json.loads(self.send("GET", f"/texts/{language}.json")[2])
            for path in (WEB / "texts").glob(f"*.{language}.json"):
                self.assertLessEqual(json.loads(path.read_text(encoding="utf-8")).items(), told.items())


class HelperTests(WindowCase):
    """An answer that is no JSON names who gave it. The message of the decoder alone, `line 1 column 1`, helps nobody."""

    def test_an_answer_without_a_result_is_told(self):
        with patch.object(server, "json", mock.Mock(wraps=json, dumps=lambda *given, **more: "")), self.assertRaisesRegex(AssertionError, r"no JSON .* but b'', 0 long, as the answer to GET /api/jobs, status 200, .*'Content-Length': '0'"):
            self.send("GET", "/api/jobs")
        self.assertEqual(self.send("HEAD", "/texts/en.json")[2], b"")  # That one has no body.
        with self.assertRaisesRegex(AssertionError, "no JSON .* but '<p>', 3 long, as the answer to a new tab"):
            understood("<p>", "a new tab")

    def test_only_a_number_in_use_is_asked_for_again(self):
        """Windows refuses the number of an earlier connection. Any other failure is one of the server, and stays one."""
        real, used = socket.create_connection, OSError(errno.EADDRINUSE, "in use")
        with patch.object(socket, "create_connection", side_effect=[used, used, real(("127.0.0.1", self.port), timeout=10)]) as asked:
            connected(self.port).close()
        self.assertEqual(asked.call_count, 3)
        for problem, times in ((ConnectionRefusedError(errno.ECONNREFUSED, "refused"), 1), (TimeoutError(), 1), (used, 20)):
            with patch.object(socket, "create_connection", side_effect=problem) as asked, self.assertRaises(type(problem)):
                connected(self.port)
            self.assertEqual(asked.call_count, times)

    def test_a_command_that_stopped_early_is_told(self):
        """It ends with 3 like one that found gaps, and only the message on the other output says why."""
        with patch.object(cli.workspace_commands, "execute", side_effect=Incomplete("the disk was too slow")):
            with self.assertRaisesRegex(AssertionError, "(?s)no result, exit code 3: .*the disk was too slow"):
                self.cli("status", self.base / "project.toml", "--json", code=None)
            self.assertEqual(self.cli("status", self.base / "project.toml", "--json", code=3), "")


class HomeTests(WindowCase):
    def test_projects_are_remembered(self):
        self.configure(source_toml("policy"))
        one = self.known()
        self.assertEqual([(x["id"], x["problem"]) for x in home.Home(self.home.place).projects()], [(one, "")])
        self.assertEqual(self.known(), one)
        self.assertEqual(len(self.home.projects()), 1)
        (self.base / "project.toml").rename(self.base / "gone.toml")
        self.assertIn("not there", self.ask("projects.list")["projects"][0]["problem"])
        self.ask("projects.forget", project=one)
        self.assertEqual(self.ask("projects.list")["projects"], [])
        self.assertTrue((self.base / "gone.toml").is_file())

    def test_a_folder_in_arabic_letters_gives_the_name(self):
        """The console calls such a project `check`, or by the figures in the name of the folder. The person called it something else."""
        for folder, project, shown in (("فحصي", "check", "فحصي"), ("٢٠٢٦", "check", "٢٠٢٦"), ("Audit", "check", "check"), ("عملاء 2026", "2026", "عملاء 2026"), ("عملاء 2027", "billing", "billing"), ("Audit 2026", "audit-2026", "audit-2026")):
            self.configure(source_toml("policy"))
            text = (self.base / "project.toml").read_text(encoding="utf-8")
            (self.base / folder).mkdir()
            (self.base / folder / "project.toml").write_text(re.sub('(?m)^project = .*$', f'project = "{project}"', text), encoding="utf-8")
            self.assertEqual(self.home.remember(self.base / folder / "project.toml")["name"], shown)

    def test_two_windows_keep_what_the_other_one_wrote(self):
        self.configure(source_toml("policy"))
        text, other, ids = (self.base / "project.toml").read_text(encoding="utf-8"), home.Home(self.home.place), []
        for n, who in enumerate((self.home, other, self.home)):
            place = self.base / f"p{n}" / "project.toml"
            place.parent.mkdir()
            place.write_text(text, encoding="utf-8")
            ids.append(who.remember(place)["id"])
        other.set(person="Rana")
        self.home.set(look="dark")
        for who in (self.home, other, home.Home(self.home.place)):
            self.assertEqual(([x["id"] for x in who.projects()], who.person, who.look), (ids[::-1], "Rana", "dark"))
            self.assertEqual(who.path(ids[1]).parent.name, "p1")
        other.forget(ids[0])
        self.home.set(language="ar")
        self.assertEqual([x["id"] for x in home.Home(self.home.place).projects()], [ids[2], ids[1]])
        (self.home.place / "window.json").write_text("{", encoding="utf-8")  # Damaged while a window is open, which still knows the list.
        self.home.set(look="light")
        self.assertEqual([x["id"] for x in home.Home(self.home.place).projects()], [ids[2], ids[1]])

    def test_two_programs_write_at_the_same_time(self):
        self.configure(source_toml("policy"))
        text = (self.base / "project.toml").read_text(encoding="utf-8")
        for n in range(40):
            (self.base / f"p{n}").mkdir()
            (self.base / f"p{n}/project.toml").write_text(text, encoding="utf-8")
        work = "import sys, pathlib\nfrom kazproof.interfaces.window.home import Home\nown = Home(pathlib.Path(sys.argv[1]))\nfor x in sys.argv[2:]: own.remember(pathlib.Path(x))"
        env = {**os.environ, "PYTHONPATH": str(ROOT / "src")}
        both = [subprocess.Popen([sys.executable, "-B", "-c", work, str(self.home.place), *(str(self.base / f"p{n}/project.toml") for n in range(first, 40, 2))], env=env, stderr=subprocess.PIPE) for first in (0, 1)]
        self.assertEqual([(x.communicate(timeout=120)[1], x.returncode) for x in both], [(b"", 0)] * 2)
        self.assertEqual({x["folder"] for x in home.Home(self.home.place).projects()}, {f"p{n}" for n in range(40)})

    def test_two_windows_save_at_the_same_time(self):
        """Each one notes where its backup lies, and no note is lost."""
        work = "import sys, pathlib\nfrom kazproof.interfaces.window.home import Home\nown = Home(pathlib.Path(sys.argv[1]))\nfor x in range(int(sys.argv[2]), 80, 2): own.save(f'p{x}', {'folder': f'/saves/{x}', 'at': '2027-01-01T00:00:00Z', 'events': x})"
        env = {**os.environ, "PYTHONPATH": str(ROOT / "src")}
        both = [subprocess.Popen([sys.executable, "-B", "-c", work, str(self.home.place), str(first)], env=env, stderr=subprocess.PIPE) for first in (0, 1)]
        self.assertEqual([(x.communicate(timeout=120)[1], x.returncode) for x in both], [(b"", 0)] * 2)
        self.assertEqual({k: v["events"] for k, v in self.home.saved().items()}, {f"p{n}": n for n in range(80)})

    def test_notes_that_cannot_be_read_now_are_not_written_over(self):
        note = {"folder": "/saves/a", "at": "2027-01-01T00:00:00Z", "events": 1}
        self.home.save("a", note)
        with mock.patch.object(Path, "read_text", side_effect=PermissionError(13, "held")), mock.patch.object(home.time, "sleep"):
            self.assertEqual(self.home.saved(), {})
            self.assertRaises(PermissionError, self.home.save, "b", note)
        self.assertEqual(self.home.saved(), {"a": note})

    def test_only_a_project_gets_into_the_list(self):
        self.write("other.toml", "a = 1")
        self.assertEqual(self.ask("projects.open", ok=False, path=str(self.base / "other.toml"))["code"], 2)
        self.assertEqual(self.home.projects(), [])

    def test_damaged_settings(self):
        for text in ("{", "[]", '{"version": 2, "projects": []}', '{"version": 1, "projects": [1]}', "[" * 5000):
            self.write("home/window.json", text)
            found = home.Home(self.home.place)
            self.assertEqual((found.projects(), found.look, bool(found.problem)), ([], "system", True))
        self.write("home/window.json", '{"version": 2, "projects": ["of a newer program"]}')
        found = home.Home(self.home.place)
        found.set(look="dark")
        found.set(look="light")  # What could not be read stays beside the new file.
        self.assertIn("of a newer program", (self.base / "home/window.json.unread").read_text(encoding="utf-8"))
        self.assertEqual(home.Home(self.home.place).look, "light")
        self.write("home/window.json", '{"version": 1, "projects": [], "look": 5, "person": "Rana"}')
        self.assertEqual((home.Home(self.home.place).look, home.Home(self.home.place).person), ("system", "Rana"))

    def test_a_file_that_is_held_for_a_moment_is_not_damaged(self):
        self.home.set(person="Rana")
        real, held = Path.read_text, [PermissionError(13, "held")] * 3
        with mock.patch.object(Path, "read_text", lambda path, *args, **more: (_ for _ in ()).throw(held.pop()) if held else real(path, *args, **more)):
            found = home.Home(self.home.place)
        self.assertEqual((found.person, found.problem), ("Rana", ""))
        with mock.patch.object(Path, "read_text", side_effect=PermissionError(13, "held")), mock.patch.object(home.time, "sleep"):
            self.assertTrue(home.Home(self.home.place).problem)

    def test_the_usual_places(self):
        self.assertEqual(home.folder({"KAZPROOF_HOME": "/x"}, "win32"), Path("/x"))
        self.assertEqual(home.folder({"LOCALAPPDATA": "/l"}, "win32"), Path("/l/KazProof"))
        self.assertEqual(home.folder({"XDG_CONFIG_HOME": "/c"}, "linux"), Path("/c/kazproof"))
        self.ask("person.set", person="Rana", look="light")
        self.assertEqual((home.Home(self.home.place).person, home.Home(self.home.place).look), ("Rana", "light"))
        self.assertEqual(self.ask("person.set", ok=False, person="a\nb")["code"], 2)


class JobTests(unittest.TestCase):
    def setUp(self):
        self.jobs = Jobs()
        self.addCleanup(self.jobs.close)

    def test_a_window_that_nobody_closed_hears_nothing_of_others(self):
        self.assertNotIn(self.jobs._step, store.LISTENERS)
        heard = []
        self.end(self.jobs.start("a", lambda: heard.append(self.jobs._step in store.LISTENERS)))
        self.end(self.jobs.start("b", lambda: 1 / 0))
        self.assertEqual((heard, self.jobs._step in store.LISTENERS), ([True], False))

    def end(self, job):
        with self.jobs.change:
            self.assertTrue(self.jobs.change.wait_for(lambda: job.ended, 10))
        return job.told()

    def test_one_after_the_other(self):
        seen, go = [], threading.Event()
        first = self.jobs.start("a", lambda: (go.wait(10), seen.append("a"))[1])
        second = self.jobs.start("b", lambda: seen.append("b"))
        self.assertEqual(second.told()["state"], "waiting")
        go.set()
        self.end(second)
        self.assertEqual(seen, ["a", "b"])
        self.assertEqual(first.told()["state"], "done")
        self.assertFalse(self.jobs.busy())

    def test_stopping_after_a_stored_step(self):
        ready, go, done = threading.Event(), threading.Event(), []

        def work():
            for listen in list(store.LISTENERS):
                listen("one")
            ready.set()
            go.wait(10)
            for listen in list(store.LISTENERS):
                listen("two")
            done.append(1)
        job = self.jobs.start("a", work)
        ready.wait(10)
        for listen in list(store.LISTENERS):  # A step of somebody else belongs to no job.
            listen("another thread")
        self.assertEqual((job.told()["steps"], job.told()["last"]), (1, "one"))
        self.jobs.stop(job.ident)
        go.set()
        told = self.end(job)
        self.assertEqual((told["state"], told["code"], done), ("stopped", 130, []))

    def test_what_the_work_does_now(self):
        """Ten minutes with one stored step told nobody how far it was, and no stop reached it."""
        seen, pick = [], lambda x: {k: x[k] for k in ("last", "now", "done", "whole", "steps")}

        def work():
            for number in each([*range(4)], "Comparing"):
                seen.append(pick(job.told()))
                if number == 1:
                    for listen in list(store.LISTENERS):
                        listen("Stored")
                    seen.append(pick(job.told()))
                if number == 2:
                    self.jobs.stop(job.ident)
        with self.jobs.change:  # It begins when its name is known.
            job = self.jobs.start("a", work)
        self.assertEqual(self.end(job)["state"], "stopped")
        self.assertEqual(seen, [{"last": "Comparing", "now": True, "done": 0, "whole": 4, "steps": 0}, {"last": "Comparing", "now": True, "done": 1, "whole": 4, "steps": 0},
                                {"last": "Stored", "now": False, "done": None, "whole": None, "steps": 1}, {"last": "Comparing", "now": True, "done": 2, "whole": 4, "steps": 1}])

    def test_stopping_before_it_began(self):
        go, seen = threading.Event(), []
        self.jobs.start("a", lambda: go.wait(10))
        waiting = self.jobs.start("b", lambda: seen.append(1))
        self.jobs.stop(waiting.ident)
        go.set()
        self.end(self.jobs.start("c", lambda: None))
        self.assertEqual((waiting.told()["state"], seen), ("stopped", []))

    def test_an_outcome_keeps_its_exit_code(self):
        told = self.end(self.jobs.start("a", lambda: Outcome("audit", {"a": 1}, ["x"], status="findings")))
        self.assertEqual((told["code"], told["outcome"]["status"], told["lines"]), (1, "findings", ["x"]))

    def test_what_the_work_tells(self):
        said = threading.Event()

        def work():
            self.jobs.tell("Reading b.md", 2, 7)
            said.set()
            return {"a": 1}
        self.jobs.tell("nobody works")
        job = self.jobs.start("a", work, label="Check now", place="/project/1", project="1")
        self.assertTrue(said.wait(10))
        self.jobs.tell("another thread")
        told = self.end(job)
        self.assertEqual([told[x] for x in ("last", "done", "whole", "label", "place", "project", "result")], ["Reading b.md", 2, 7, "Check now", "/project/1", "1", {"a": 1}])

    def test_the_list_has_no_results(self):
        self.end(self.jobs.start("a", lambda: {"much": "x"}))
        begun, go = threading.Event(), threading.Event()
        running = self.jobs.start("b", lambda: (begun.set(), go.wait(10)))
        self.jobs.start("c", lambda: None)
        self.assertTrue(begun.wait(10))
        self.jobs.stop(running.ident)
        self.assertEqual([(x["title"], x["state"], x["stopping"], "result" in x) for x in self.jobs.every() if x["title"] != "b"], [("a", "done", False, False), ("c", "waiting", False, False)])
        self.assertTrue(self.jobs.every()[1]["stopping"])
        go.set()

    def test_only_the_last_results_are_held(self):
        with patch.object(window_jobs, "RESULTS", 2):
            all_of_them = [self.jobs.start("a", lambda n=n: {"n": n}) for n in range(4)]
            self.end(all_of_them[-1])
        self.assertEqual([(x.told()["state"], x.told()["result"], x.told().get("forgotten", False)) for x in all_of_them], [("done", None, True), ("done", None, True), ("done", {"n": 2}, False), ("done", {"n": 3}, False)])

    def test_nothing_ends_the_worker(self):
        def ends(problem):
            raise problem
        for problem, state, code in ((KeyboardInterrupt(), "stopped", 130), (SystemExit(0), "failed", 4), (GeneratorExit(), "failed", 4), (MemoryError(), "failed", 4)):
            told = self.end(self.jobs.start("a", lambda problem=problem: ends(problem)))
            self.assertEqual((told["state"], told["code"]), (state, code))
            self.assertTrue(told["error"])
        self.assertEqual(self.end(self.jobs.start("a", lambda: None))["state"], "done")

    def test_ending_all_work(self):
        begun, go = threading.Event(), threading.Event()

        def work():
            begun.set()
            go.wait(10)
            for listen in list(store.LISTENERS):
                listen("one")
        first, second = self.jobs.start("a", work), self.jobs.start("b", lambda: None)
        self.assertTrue(begun.wait(10))
        self.assertFalse(self.jobs.close(0.05))  # It is in the middle of a step.
        self.assertEqual((second.told()["state"], second.told()["error"]), ("stopped", "stopped before it began"))
        go.set()
        self.assertTrue(self.jobs.close(10))
        self.assertEqual((first.told()["state"], first.told()["code"]), ("stopped", 130))

    def test_the_listener_is_gone_afterwards(self):
        jobs = Jobs()
        self.assertTrue(jobs.close())
        self.assertNotIn(jobs._step, store.LISTENERS)
        self.assertRaises(ValueError, jobs.start, "a", lambda: None)


class EndTests(WindowCase):
    """Quitting from the page, Ctrl+C, and a page that was closed."""

    def serve(self, **given):
        """A second server for the same window, which the test ends."""
        shown = []
        thread = threading.Thread(target=server.serve, args=(self.window,), kwargs={"show": shown.append, "port": free(), **given}, daemon=True)
        thread.start()
        until = time.monotonic() + 60
        while not shown and time.monotonic() < until:
            time.sleep(0.01)
        self.port = int(re.search(r":(\d+)/", shown[0])[1])
        return thread

    def test_quitting_from_the_page(self):
        go = threading.Event()
        self.addCleanup(go.set)
        thread = self.serve()
        self.window.actions["long"] = Action("long", "", {}, lambda *_: go.wait(10) and {}, long=True)
        self.assertEqual(self.send("POST", "/api/quit", b'{"anyway": true}', X_KazProof_Key=None)[0], 403)
        job = self.call("/api/start/long")["job"]
        for given in ({}, {"anyway": 1}, {"anyway": False}):
            self.assertIn("still running", self.call("/api/quit", **given)["error"])
        self.assertTrue(thread.is_alive())
        self.assertTrue(self.call("/api/quit", anyway=True)["ok"])
        self.assertTrue(json.loads(self.send("GET", f"/api/jobs/{job}")[2])["stopping"])  # The page still sees how its work ends.
        self.assertFalse(self.call("/api/start/long")["ok"])
        go.set()
        thread.join(10)
        self.assertFalse(thread.is_alive())
        self.assertRaises(OSError, self.send, "GET", "/")

    def test_a_page_that_was_closed(self):
        go = threading.Event()
        self.addCleanup(go.set)
        self.window.actions["long"] = Action("long", "", {}, lambda *_: go.wait(10) and {}, long=True)
        self.call("/api/start/long")  # Before the second server counts the time. Otherwise it can end before this arrives.
        thread = self.serve(idle=0.6)
        time.sleep(1.5)
        self.assertTrue(thread.is_alive())  # Work is never left alone.
        for _ in range(3):  # Neither a stranger nor time without a request of the page keeps it open.
            self.send("GET", "/", X_KazProof_Key=None)
        go.set()
        thread.join(10)
        self.assertFalse(thread.is_alive())

    def test_a_hidden_page_speaks_seldom(self):
        self.assertEqual(json.loads(self.send("GET", "/api/jobs")[2])["jobs"], [])  # Before the second server counts the time, or it can end before this arrives.
        thread = self.serve(idle=0.2)
        time.sleep(1.2)
        self.assertTrue(thread.is_alive())
        self.call("/api/quit")
        thread.join(10)
        self.assertFalse(thread.is_alive())

    def test_ctrl_c_in_the_terminal(self):
        """A real program, interrupted while it works: it ends after the step, says so, and shows no traceback."""
        code = "\n".join(["import sys, time", f"sys.path.insert(0, {str(ROOT / 'src')!r})", "from kazproof.interfaces import cli", "from kazproof.interfaces.window import actions, server", "from kazproof.storage import store",
                          "def slow(context, given):", "    for n in range(1000):", "        time.sleep(0.05)", "        for listen in list(store.LISTENERS): listen(str(n))",
                          "known = actions.every()", "server.every = lambda: {**known, 'slow': actions.Action('slow', '', {}, slow, long=True)}", f"sys.exit(cli.main(['app', '--no-browser', '--port', '{free()}']))"])
        windows = sys.platform == "win32"
        with subprocess.Popen([sys.executable, "-X", "utf8", "-c", code], stdout=subprocess.PIPE, stderr=subprocess.PIPE, encoding="utf-8", env={**os.environ, "KAZPROOF_HOME": str(self.base / "own")},
                              **({"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP} if windows else {})) as program:
            try:
                found = re.search(r":(\d+)/#once=([\w-]+)", program.stdout.readline())
                self.port = int(found[1])
                self.window.key = json.loads(self.send("POST", "/api/enter", json.dumps({"once": found[2]}).encode(), X_KazProof_Key=None)[2])["key"]
                job = self.call("/api/start/slow")["job"]
                while not json.loads(self.send("GET", f"/api/jobs/{job}")[2])["steps"]:
                    time.sleep(0.02)
                program.send_signal(signal.CTRL_BREAK_EVENT if windows else signal.SIGINT)
                out, err = program.communicate(timeout=20)
            finally:
                program.kill()
        self.assertEqual((program.returncode, err), (0, ""))
        self.assertIn("ends after the current step", out)


class TextTests(unittest.TestCase):
    """Every text exists in both languages with the same blanks, and every text that a page names exists."""

    def test_both_languages(self):
        for path in sorted((WEB / "texts").glob("*.en.json")):
            english = json.loads(path.read_text(encoding="utf-8"))
            arabic = json.loads(path.with_name(path.name.replace(".en.", ".ar.")).read_text(encoding="utf-8"))
            self.assertEqual(english.keys(), arabic.keys(), path.name)
            for key in english:
                self.assertTrue(key.startswith(path.name.split(".")[0] + "."), key)
                self.assertEqual(sorted(re.findall(r"\{\w+\}", english[key])), sorted(re.findall(r"\{\w+\}", arabic[key])), key)
                self.assertRegex(arabic[key], r"[\u0600-\u06ff]", key)

    def test_the_page_names_only_known_texts(self):
        known = {k for p in (WEB / "texts").glob("*.en.json") for k in json.loads(p.read_text(encoding="utf-8"))}
        for path in WEB.rglob("*.js"):
            code = path.read_text(encoding="utf-8")
            self.assertEqual({x for x in re.findall(r'\bt\("([\w.]+)"', code)} - known, set(), path.name)
            for word in ("innerHTML", "insertAdjacentHTML", "document.write", "eval(", "http://", "https://"):
                self.assertNotIn(word, code.replace('["innerHTML", "outerHTML", "srcdoc"]', ""), path.name)


class HeadTests(unittest.TestCase):
    def test_the_first_answer_names_all_parts(self):
        """A module that another one names first is asked for late, so the head names each of them."""
        head = (WEB / "index.html").read_text(encoding="utf-8")
        self.assertEqual({x.relative_to(WEB).as_posix() for x in WEB.rglob("*.js")}, {*re.findall(r'(?:modulepreload" href|script[^>]* src)="/([^"]+)"', head)})
        self.assertEqual({x.relative_to(WEB).as_posix() for x in WEB.rglob("*.css")}, {*re.findall(r'stylesheet" href="/([^"]+)"', head)})


class CoreTests(WindowCase, CauseCase):
    def test_how_much_waits_is_the_number_of_the_list(self):
        """The same as in the console and on the page that lists it, also after a decision."""
        self.evaluate()
        project = self.known()
        listed = lambda *more: self.result("review", "search", self.config, *more)
        told = listed("--limit", "0")["waiting"]
        self.assertGreater(told, 0)
        self.assertEqual(self.ask("core.waiting", project=project), {"waiting": told})
        self.assertEqual(self.ask("review.list", project=project, limit=0)["result"]["waiting"], told)
        finding = next(x for x in listed("--limit", "200")["items"] if x["kind"] == "finding")
        self.cli("review", "triage", self.config, finding["id"], "--status", "triaged", "--reason", "Seen", "--actor", "sam")
        self.assertEqual(self.ask("core.waiting", project=project), {"waiting": told - 1})
        self.assertEqual(self.ask("core.waiting", ok=False, project="0123456789abcdef")["code"], 2)
        self.assertEqual(self.ask("core.waiting", ok=False)["code"], 2)

    def test_what_this_program_is(self):
        found = self.ask("core.about")
        self.assertIn(found["version"], self.cli("--version"))
        self.assertEqual((Path(found["settings"]), found["problem"]), (self.home.place / home.FILE, ""))


@unittest.skipUnless(CHROME, "needs Chrome or Edge")
class PageTests(WindowCase):
    def test_the_history_of_the_browser_never_gets_the_key(self):
        """It is kept on the disk and copied to other computers. The word in the address works once, so it may stand there."""
        with Browser() as page:
            page.do("Page.addScriptToEvaluateOnNewDocument", source="window.kept = [location.href]; for (const name of ['pushState', 'replaceState']) { const real = history[name]; history[name] = function (...given) { real.apply(this, given); kept.push(location.href); }; }")
            page.open(self.window.address("/help"))
            page.wait("document.body.dataset.ready && location.hash === '#/help'")
            kept = page.js("kept")
            self.assertIn("#once=", kept[0])
            self.assertEqual([x for x in kept if self.window.key in x], [])
            self.assertEqual(page.js("sessionStorage.getItem('key')"), self.window.key)

    def test_the_frame_in_a_browser(self):
        self.configure(source_toml("policy"))
        self.known()
        with Browser() as page:
            page.open(self.address())
            page.wait("document.body.dataset.ready")
            self.assertNotIn(self.window.key, page.js("location.href"))
            self.assertEqual(page.js("getComputedStyle(document.body).backgroundColor"), "rgb(14, 22, 38)")
            page.dark(False)
            self.assertEqual(page.js("getComputedStyle(document.body).backgroundColor"), "rgb(255, 255, 255)")
            page.click("#own")
            page.fill("header select", "ar")
            page.wait("document.documentElement.dir === 'rtl'")
            self.assertIn("المشاريع", page.wait("document.querySelector('h1')?.innerText.includes('المشاريع') && document.body.innerText"))
            self.assertEqual(home.Home(self.home.place).language, "ar")
            page.size(400)
            self.assertLessEqual(page.js("document.documentElement.scrollWidth"), 400)
            self.assertEqual(page.errors, [])
            self.assertEqual([x for x in page.asked if not x.startswith((f"http://127.0.0.1:{self.port}/", "about:", "data:", "blob:"))], [])


if __name__ == "__main__":
    unittest.main()
