"""KazProof as a program of this computer: the address that works once, one window at a time, the setup and its removal, and the setup file."""
from __future__ import annotations

import ast
from contextlib import redirect_stderr, redirect_stdout
import ctypes
import hashlib
import http.server
import importlib
import io
import json
import os
from pathlib import Path, PureWindowsPath
import random
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch
import zipfile
import zlib

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests"), str(ROOT / "tools")]

import icon
import kazproof
from kazproof.interfaces import cli
from kazproof.interfaces.window import computer, home, program, server, setup
from kazproof.interfaces.window.actions import Action
from kazproof.sources import programs
import release
import setup_file
from support import desktop
from support.project import CONFIG, source_toml
from support.browser import CHROME, Browser, connected, understood
from support.desktop import PACKAGE, PATH, Registry, Stand, Unseen, until
from support.window import WindowCase

WINDOWS = sys.platform == "win32"
VERSION = kazproof.__version__
REAL_RUNNING = setup.running
REAL_SHOW = cli.show_address
SETTINGS = b'{"version": 1, "projects": ["C:/work/project.toml"], "person": "Kim Example", "language": "ar", "look": "dark"}'


class Folder(unittest.TestCase):
    def setUp(self):
        place = tempfile.TemporaryDirectory(prefix="kp-windows ä-", ignore_cleanup_errors=True)
        self.base = Path(place.name).resolve()

        def gone():
            place.cleanup()
            return not self.base.exists()
        self.addCleanup(until, gone)  # A program that was just closed holds its folder a moment longer.


# The address, and one window at a time ----------------------------------------------------------

class DoorTests(WindowCase):
    def enter(self, given, **heads):
        status, _, data = self.send("POST", "/api/enter", json.dumps(given).encode(), X_KazProof_Key=None, **heads)
        return status, json.loads(data)

    def word(self, address):
        return re.search(r"#once=([\w-]+)&", address)[1]

    def test_an_address_works_once(self):
        """The command line of a browser can be read by others, so what stands there is worth nothing afterwards."""
        address = self.window.address("/project/a b")
        self.assertNotIn(self.window.key, address)
        self.assertTrue(address.startswith(f"http://127.0.0.1:{self.port}/#once="))
        self.assertIn("page=%2Fproject%2Fa%20b", address)
        word = self.word(address)
        self.assertEqual(self.enter({"once": word}, Origin="http://evil.example")[0], 403)
        self.assertEqual(self.enter({"once": word}, Host="evil.example")[0], 403)
        self.assertEqual(self.enter({"once": word}), (200, {"ok": True, "key": self.window.key}))
        status, told = self.enter({"once": word})
        self.assertEqual(status, 403)
        self.assertIn("open KazProof again", told["error"])

    def test_no_other_word_opens_the_door(self):
        self.window.address()
        for given in ({}, {"once": ""}, {"once": None}, {"once": ["x"]}, {"once": self.window.key}, {"once": self.window.secret}, [], "x", None):
            with self.subTest(given):
                status, told = self.enter(given)
                self.assertEqual((status, told["ok"]), (403, False))
                self.assertNotIn(self.window.key, json.dumps(told))
        self.assertEqual(self.window.entered, 0)

    def test_an_address_becomes_old(self):
        word = self.word(self.window.address())
        now = time.monotonic()
        with patch.object(server.time, "monotonic", lambda: now + server.FRESH + 1):
            self.assertRaises(server.NotPermitted, self.window.enter, {"once": word})

    def test_the_address_of_a_terminal_waits_and_works_once(self):
        """A person reads it, does something else, and opens it later. Afterwards it is worth nothing."""
        word = self.word(self.window.address(patient=True))
        for _ in range(server.OFFERED + 5):  # Other addresses do not push it out.
            self.window.address()
        now = time.monotonic()
        with patch.object(server.time, "monotonic", lambda: now + 30 * 86400):
            self.assertEqual(self.window.enter({"once": word})["key"], self.window.key)
            self.assertRaises(server.NotPermitted, self.window.enter, {"once": word})
        self.assertEqual(len(self.window.words), server.OFFERED - 1)

    def test_the_first_stop_for_a_port_that_a_person_chose(self):
        """It has one page, and only this page may ask the window to remove what others left."""
        self.window.door = 5
        address = self.window.address("/help")
        self.assertRegex(address, rf"^http://127\.0\.0\.1:5/#once=[\w-]+&page=%2Fhelp.*&at={self.port}$")
        self.assertTrue(self.window.address("/", patient=True).startswith(f"http://127.0.0.1:{self.port}/#once="))  # A person can sit at the other end of a tunnel.
        self.assertTrue(server.knock(self.port, self.window.secret, direct=True).startswith(f"http://127.0.0.1:{self.port}/#once="))
        self.assertTrue(server.knock(self.port, self.window.secret).startswith("http://127.0.0.1:5/#once="))
        for origin in (None, "http://evil.example", f"http://127.0.0.1:{self.port}", "http://127.0.0.1:6", "null"):
            status, heads, _ = self.send("GET", "/fresh", X_KazProof_Key=None, Origin=origin)
            self.assertNotIn("Clear-Site-Data", heads, origin)
            self.assertNotIn("Access-Control-Allow-Origin", heads, origin)
            self.assertIn(status, (403, 404))
        self.assertIn("Clear-Site-Data", self.send("GET", "/fresh", X_KazProof_Key=None, Origin="http://127.0.0.1:5")[1])
        self.assertEqual(self.enter({"once": self.word(address)})[0], 200)
        self.assertNotIn("Clear-Site-Data", self.send("GET", "/fresh", X_KazProof_Key=None, Origin="http://127.0.0.1:5")[1])  # An open page would lose its key.
        first = server.door(self.window)
        threading.Thread(target=first.serve_forever, args=(0.05,), daemon=True).start()
        self.addCleanup(first.server_close)
        self.addCleanup(first.shutdown)
        real, self.port = self.port, first.server_port
        try:
            for path, status in (("/", 200), ("/door.js", 200), ("/app.js", 404), ("/index.html", 404), ("/api/jobs", 404), ("/fresh", 404)):
                got = self.send("GET", path)
                self.assertEqual(got[0], status, path)
                self.assertNotIn(self.window.key.encode(), got[2])
            for path in ("/api/enter", "/api/ask/projects.list", "/api/quit"):
                self.assertEqual(self.send("POST", path, b"{}")[0], 404, path)
            self.assertIn(f"connect-src http://127.0.0.1:{real};", self.send("GET", "/")[1]["Content-Security-Policy"])
        finally:
            self.port = real

    def test_the_door_leads_nowhere_else(self):
        """Only these two questions need no key, and they take little."""
        word = self.word(self.window.address())
        self.assertNotIn(self.window.key.encode(), self.send("POST", "/api/enter/x", json.dumps({"once": word}).encode(), X_KazProof_Key=None)[2])
        self.assertEqual(self.enter({"once": word})[0], 200)
        for path in ("/api/enter/x", "/api/knock/x", "/api/bye", "/api/quit", "/api/ask/enter", "/api/start/knock", "/enter"):
            self.assertEqual(self.send("POST", path, b"{}", X_KazProof_Key=None)[0], 403, path)
        self.assertEqual(self.send("GET", "/api/enter", X_KazProof_Key=None)[0], 403)
        self.assertEqual(self.send("POST", "/api/enter", b"{" + b" " * server.NOTE + b"}", X_KazProof_Key=None)[0], 413)
        self.assertEqual(self.send("POST", "/api/enter", b"{", X_KazProof_Key=None)[0], 200)
        self.assertFalse(json.loads(self.send("POST", "/api/enter", b"{", X_KazProof_Key=None)[2])["ok"])

    def test_a_second_start_gets_an_address(self):
        address = server.knock(self.port, self.window.secret)
        self.assertEqual(self.enter({"once": self.word(address)})[1]["key"], self.window.key)
        self.write("docs/a.md", "# A\n")
        self.configure(source_toml("docs"))
        config = self.config
        found = server.knock(self.port, self.window.secret, str(config))
        self.assertIn(f"page=%2Fproject%2F{self.home.projects()[0]['id']}", found)
        self.assertIsNone(server.knock(self.port, self.window.secret, str(self.base / "no.toml")))

    def test_who_does_not_know_the_secret_gets_nothing(self):
        for secret in ("", "x", self.window.key, self.window.secret[:-1]):
            self.assertIsNone(server.knock(self.port, secret), secret)
        for given in ({}, {"nonce": "a", "project": "", "proof": "ü"}, {"nonce": "a", "project": "", "proof": "0" * 64}, {"nonce": 1, "project": "", "proof": ""}, []):
            status, _, data = self.send("POST", "/api/knock", json.dumps(given).encode(), X_KazProof_Key=None)
            self.assertEqual(status, 403)
            self.assertNotIn(b"127.0.0.1", data)
        proof = server.proven(self.window.secret, "ask", "a", "")  # What was heard for one question fits no other one.
        self.assertEqual(self.send("POST", "/api/knock", json.dumps({"nonce": "a", "project": "C:/x", "proof": proof}).encode(), X_KazProof_Key=None)[0], 403)

    def test_another_program_at_the_port_learns_nothing(self):
        """The window ended without cleaning up, and something else has its port by now."""
        heard = []
        for said in (b"", b"hello", b"[]", b"{}", b'{"ok": true, "address": "http://127.0.0.1:PORT/#once=x", "proof": "00"}', b'{"address": 1, "proof": 1}', b"[" * 90_000):
            class Other(http.server.BaseHTTPRequestHandler):
                def do_POST(self):
                    heard.append(self.rfile.read(int(self.headers["Content-Length"])))
                    self.send_response(200)
                    self.end_headers()
                    self.wfile.write(said.replace(b"PORT", str(self.server.server_port).encode()))

                def log_message(self, *_):
                    pass
            with http.server.HTTPServer(("127.0.0.1", 0), Other) as other:
                thread = threading.Thread(target=other.handle_request)
                thread.start()
                self.assertIsNone(server.knock(other.server_port, self.window.secret, wait=5))
                thread.join(10)
        self.assertEqual(len(heard), 7)
        self.assertFalse([x for x in heard if self.window.secret.encode() in x or self.window.key.encode() in x])
        self.assertIsNone(server.knock(other.server_port, self.window.secret, wait=2))  # Nobody is there any more.

    def test_a_goodbye_ends_it_sooner(self):
        self.enter({"once": self.word(self.window.address())})
        ends = []

        def serve():
            server.serve(self.window, show=lambda address: None, idle=600)
            ends.append(time.monotonic())
        self.window.actions["long"] = Action("long", "", {}, lambda *_: go.wait(20) and {}, long=True)
        go = threading.Event()
        self.addCleanup(go.set)
        with patch.object(server, "LEFT", 1.0):
            thread = threading.Thread(target=serve, daemon=True)
            thread.start()
            until(lambda: self.window.port != self.port)
            self.port = self.window.port
            self.assertEqual(self.send("POST", "/api/bye", b"{}", X_KazProof_Key=None)[0], 403)
            self.call("/api/bye")
            self.send("GET", "/api/jobs")  # Another page of the same window is still open.
            time.sleep(2)
            self.assertTrue(thread.is_alive())
            self.call("/api/start/long")
            self.call("/api/bye")
            time.sleep(2)
            self.assertTrue(thread.is_alive())  # Work is never left alone.
            go.set()
            thread.join(10)
            self.assertFalse(thread.is_alive())

    def test_without_a_time_a_goodbye_ends_nothing(self):
        with patch.object(server, "LEFT", 0.1):
            thread = threading.Thread(target=server.serve, args=(self.window,), kwargs={"show": lambda address: None}, daemon=True)
            thread.start()
            until(lambda: self.window.port != self.port)
            self.port = self.window.port
            self.call("/api/bye")
            time.sleep(1)
            self.assertTrue(thread.is_alive())
            self.window.over.set()
            thread.join(10)


class OnlyTests(Folder):
    def test_one_at_a_time(self):
        first, second = program.Only(self.base / "own"), program.Only(self.base / "own")
        self.assertTrue(first.take())
        self.assertFalse(second.take())
        second.give_back()  # Whoever does not have it takes nothing away.
        program.note(self.base / "own", port=1, secret="x")
        self.assertFalse(second.take())
        first.give_back()
        self.assertFalse((self.base / "own" / program.NOTE).exists())
        self.assertTrue(second.take())
        second.give_back()

    def test_a_program_that_was_killed_is_not_in_the_way(self):
        code = f"import sys; sys.path.insert(0, {str(ROOT / 'src')!r}); from pathlib import Path; from kazproof.interfaces.window.program import Only; o = Only(Path({str(self.base)!r})); print(o.take(), flush=True); input()"
        with subprocess.Popen([sys.executable, "-c", code], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True) as other:
            self.assertEqual(other.stdout.readline().strip(), "True")
            only = program.Only(self.base)
            self.assertFalse(only.take())
            other.kill()
        self.assertTrue(until(only.take, 10))
        only.give_back()

    def test_a_note_that_does_not_fit(self):
        good = {"port": 5, "secret": "x", "opened": 1.5, "browsers": [7]}
        program.note(self.base, **good)
        self.assertEqual(program.noted(self.base), good)
        for data in (b"", b"[]", b"{}", b"\xff", b"[" * 5000, *(json.dumps({**good, **bad}).encode() for bad in ({"port": 0}, {"port": True}, {"port": "5"}, {"port": 70000}, {"secret": 1}, {"browsers": 7}, {"browsers": ["7"]}, {"opened": "x"}))):
            (self.base / program.NOTE).write_bytes(data)
            self.assertEqual(program.noted(self.base), {}, data[:60])

    def test_the_other_one_may_still_be_starting(self):
        asked = []

        def ask(port, secret, project):
            asked.append(project)
            return "address" if len(asked) > 2 else None
        self.assertIsNone(program.running(self.base, ask, seconds=0.3))
        self.assertEqual(asked, [])  # Without a note there is nobody to ask.
        program.note(self.base, port=5, secret="x")
        self.assertEqual(program.running(self.base, ask, "p", seconds=5), ("address", {"port": 5, "secret": "x"}))
        self.assertEqual(asked, ["p"] * 3)

    def forward(self, show):
        with patch.object(program, "bring_forward", show):
            return program.forward(self.base)

    def test_a_window_that_is_still_coming(self):
        """Many people click twice. The second start waits for the window of the first one and opens none of its own."""
        looks = []

        def show(numbers):
            looks.append(numbers)
            if len(looks) == 2:
                program.note(self.base, port=5, secret="x", opened=time.time(), browsers=[7])
            return 7 in numbers and len(looks) > 3
        program.note(self.base, port=5, secret="x", opened=time.time())
        self.assertTrue(self.forward(show))
        self.assertEqual(looks, [[], [], [7], [7]])
        for opened in (0, time.time() - program.COMING - 1, time.time() + 9999):  # It was closed a while ago, or the clock was changed.
            program.note(self.base, port=5, secret="x", opened=opened, browsers=[7])
            began = time.monotonic()
            self.assertFalse(self.forward(lambda numbers: False))
            self.assertLess(time.monotonic() - began, 2)


class BrowserTests(Folder):
    """Which browser opens the window. No program is started here."""

    def setUp(self):
        super().setUp()
        self.stand = Stand(self.base)

    def there(self, name):
        path = self.base / "apps" / name
        desktop.put(path, b"")
        return path

    def test_the_browser_of_the_person_comes_first(self):
        chrome, edge = self.there("chrome.exe"), self.there("msedge.exe")
        here, own = self.stand.computer, self.stand.registry
        self.assertIsNone(program.browser(here))
        own.everyone = {(rf"{computer.APPS}\msedge.exe", ""): (str(edge), 1)}
        self.assertEqual(program.browser(here), edge)
        own.held[rf"{computer.APPS}\chrome.exe", ""] = (f'"{chrome}"', 1)
        self.assertEqual(program.browser(here), edge)
        own.held[program.CHOSEN, "ProgId"] = ("ChromeHTML", 1)
        self.assertEqual(program.browser(here), chrome)
        chrome.unlink()  # The registry names what is not there any more.
        self.assertEqual(program.browser(here), edge)
        own.everyone = {(rf"{computer.APPS}\msedge.exe", ""): (str(self.there("evil.exe")), 1)}
        self.assertIsNone(program.browser(here))

    def test_the_usual_places(self):
        usual = self.base / "files" / program.BROWSERS["msedge.exe"]
        desktop.put(usual, b"")
        self.stand.computer.environ = {"ProgramFiles(x86)": str(self.base / "files")}
        self.assertEqual(program.browser(self.stand.computer), usual)

    def test_the_window_gets_a_profile_of_its_own(self):
        edge = self.there("msedge.exe")
        self.assertIsNone(program.own_window(self.stand.computer, "http://127.0.0.1:5/#once=x"))
        self.stand.registry.everyone = {(rf"{computer.APPS}\msedge.exe", ""): (str(edge), 1)}
        self.assertEqual(program.own_window(self.stand.computer, "http://127.0.0.1:5/#once=x"), 4001)
        words, = self.stand.started
        self.assertEqual(words[:3], [str(edge), "--app=http://127.0.0.1:5/#once=x", f"--user-data-dir={self.base / 'settings' / program.PROFILE}"])

    def test_no_browser_signs_in_to_windows_with_an_empty_password(self):
        """A profile that does not say when the password was looked at makes Chrome and Edge try an empty one, and Windows locks the account after some of these. So the profile says it before any browser starts."""
        edge, profile = self.there("msedge.exe"), self.base / "settings" / program.PROFILE
        self.stand.registry.everyone = {(rf"{computer.APPS}\msedge.exe", ""): (str(edge), 1)}
        seen = []
        usual = self.stand.computer.start
        self.stand.computer.start = lambda words: seen.append(json.loads((profile / program.STATE).read_bytes())) or usual(words)
        before = int((time.time() + 11644473600) * 1_000_000)
        self.assertEqual(program.own_window(self.stand.computer, "http://127.0.0.1:5/#once=x"), 4001)
        about, = (x["password_manager"] for x in seen)
        self.assertIs(about["os_password_blank"], False)
        self.assertLessEqual(before, int(about["os_password_last_changed"]))
        self.assertLess(int(about["os_password_last_changed"]) - before, 60_000_000)
        first = (profile / program.STATE).read_bytes()
        program.own_window(self.stand.computer, "http://127.0.0.1:5/#once=x")
        self.assertEqual((profile / program.STATE).read_bytes(), first)  # What the browser has written since then stays.
        for held, after in ((b'{"browser": {"x": 1}}', True), (b'{"password_manager": {"other": 1}, "y": 2}', True), (b"not json", False), (b"[1]", False)):
            with self.subTest(held):
                (profile / program.STATE).write_bytes(held)
                program.prepare(profile)
                now = (profile / program.STATE).read_bytes()
                self.assertEqual(b"os_password_last_changed" in now, after)
                if after:
                    kept = json.loads(now)
                    self.assertTrue(all(kept[k] == v for k, v in json.loads(held).items() if k != "password_manager"))
                    self.assertEqual(kept["password_manager"].get("other"), json.loads(held).get("password_manager", {}).get("other"))
                else:
                    self.assertEqual(now, held)

    def test_the_browser_of_the_tests_gets_such_a_profile_too(self):
        from support import browser as tests_browser
        seen = []

        def started(words, **more):
            folder = Path(next(w for w in words if w.startswith("--user-data-dir=")).partition("=")[2])
            seen.append(json.loads((folder / program.STATE).read_bytes()))
            raise OSError("no browser is started in this test")
        with patch.object(tests_browser, "CHROME", "chrome"), patch.object(tests_browser.subprocess, "Popen", started), self.assertRaises(OSError):
            tests_browser.Browser()
        self.assertIn("os_password_last_changed", seen[0]["password_manager"])

        def refused(words):
            raise OSError("not allowed")
        self.stand.computer.start = refused
        self.assertIsNone(program.own_window(self.stand.computer, "http://127.0.0.1:5/#once=x"))

    def test_other_systems(self):
        self.stand.computer.windows = False
        with patch.object(program, "find", lambda name: None), patch.object(program, "ELSEWHERE", ()):
            self.assertIsNone(program.browser(self.stand.computer))
        with patch.object(program, "find", lambda name: str(self.there(name)) if name == "chromium" else None), patch.object(program, "ELSEWHERE", ()):
            self.assertEqual(program.browser(self.stand.computer).name, "chromium")


class StartTests(Folder):
    """`kazproof app --window` from the first start to the last page, with a stand-in for the browser."""

    def setUp(self):
        super().setUp()
        self.place = self.base / "own"
        self.stand = Stand(self.base)
        self.stand.computer.settings = self.place
        edge = self.base / "apps/msedge.exe"
        desktop.put(edge, b"")
        self.stand.registry.everyone = {(rf"{computer.APPS}\msedge.exe", ""): (str(edge), 1)}
        self.usual, self.out = [], io.StringIO()
        for one in (patch.dict(os.environ, {"KAZPROOF_HOME": str(self.place)}), patch.object(computer, "here", lambda: self.stand.computer), patch.object(cli, "show_address", lambda address: self.usual.append(address) or True)):
            one.start()
            self.addCleanup(one.stop)

    def run_first(self, *words):
        ends = []
        thread = threading.Thread(target=lambda: ends.append(cli.main(["app", *words])), daemon=True)
        with redirect_stdout(self.out):
            thread.start()
            until(lambda: program.noted(self.place).get("secret") and (self.stand.started or self.usual or "--no-browser" in words))
        return thread, ends

    def leave(self, address):
        from support.window import http as web
        port, word = re.search(r":(\d+)/#once=([\w-]+)", address).groups()
        line = web.client.HTTPConnection("127.0.0.1", int(port), timeout=10)
        line.sock = connected(int(port))
        line.request("POST", "/api/enter", json.dumps({"once": word}))
        key = understood(line.getresponse().read(), "the word of the address")["key"]
        line.request("POST", "/api/quit", "{}", {"X-KazProof-Key": key})
        self.assertTrue(understood(line.getresponse().read(), "the wish to end")["ok"])
        line.close()
        return key

    def test_the_second_start_brings_the_window(self):
        thread, ends = self.run_first("--window")
        address = next(w for w in self.stand.started[0] if w.startswith("--app=")).removeprefix("--app=")
        until(lambda: program.noted(self.place).get("browsers"))
        told = io.StringIO()
        with patch.object(program, "bring_forward", lambda numbers: numbers == [4001]), redirect_stdout(told):
            self.assertEqual(cli.main(["app", "--window"]), 0)
        self.assertEqual(len(self.stand.started), 1)
        self.assertIn("is open already", told.getvalue())
        with patch.object(program, "bring_forward", lambda numbers: False), patch.object(program, "COMING", 0), redirect_stdout(told):  # The person closed it, and the server still waits.
            self.assertEqual(cli.main(["app", "--window"]), 0)
        self.assertEqual(len(self.stand.started), 2)
        self.assertEqual(program.noted(self.place)["browsers"], [4001, 4002])
        self.assertNotIn(re.search(r"#once=([\w-]+)", address)[1], self.stand.started[1][1])
        with redirect_stdout(told):
            self.assertEqual(cli.main(["app"]), 0)  # without a window of its own
        self.assertEqual(len(self.usual), 1)
        key = self.leave(self.usual[0])
        thread.join(20)
        self.assertEqual(ends, [0])
        self.assertFalse(any(key in w for words in self.stand.started for w in words) or key in self.usual[0])
        self.assertEqual([p.name for p in self.place.iterdir() if p.is_file() and key.encode() in p.read_bytes()], [])
        self.assertFalse((self.place / program.NOTE).exists())
        self.assertTrue((only := program.Only(self.place)).take())
        only.give_back()

    def test_without_such_a_browser_the_usual_one_opens(self):
        self.stand.registry.everyone = {}
        thread, ends = self.run_first("--window")
        self.leave(self.usual[0])
        thread.join(20)
        self.assertEqual((ends, self.stand.started), ([0], []))

    def test_a_browser_that_shows_no_window(self):
        """An installed browser can still refuse, for example by a rule of a company. Then the usual one opens after a while."""
        with patch.object(cli, "LATE", 0.5):
            thread, ends = self.run_first("--window")
        address, = until(lambda: self.usual)
        self.leave(address)
        thread.join(20)
        self.assertEqual(ends, [0])

    def test_only_the_address(self):
        old, new = (self.place / f".tmp-abcd123{n}" for n in range(2))
        for x in (old, new):
            desktop.put(x, b"half")
        os.utime(old, (1, 1))
        thread, ends = self.run_first("--no-browser")
        until(lambda: not old.exists())  # What a killed window left goes with the next start.
        self.assertTrue(new.exists())
        address, = re.findall(r"http://\S+", self.out.getvalue())
        self.assertIn("works once", self.out.getvalue())
        with redirect_stdout(told := io.StringIO()):
            self.assertEqual(cli.main(["app", "--no-browser"]), 0)
        self.assertIn("for two minutes", told.getvalue())
        second = re.search(r"http://\S+", told.getvalue())[0]
        self.assertNotEqual(second, address)
        key = self.leave(second)  # Both of them lead in, and neither one holds the key.
        self.assertNotIn(key, self.out.getvalue() + told.getvalue())
        thread.join(20)
        self.assertEqual((ends, self.usual, self.stand.started), ([0], [], []))

    def test_one_that_gives_no_answer(self):
        only = program.Only(self.place)
        only.take()
        self.addCleanup(only.give_back)
        real = program.running
        with patch.object(program, "running", lambda *given: real(*given, seconds=0.2)), redirect_stderr(told := io.StringIO()):
            self.assertEqual(cli.main(["app", "--window"]), 2)
        self.assertIn("gives no answer", told.getvalue())
        self.assertEqual((self.stand.started, self.usual), ([], []))

    def test_the_key_is_not_printed_with_a_window(self):
        """An agent that opens the window keeps what is printed, and could then decide in the name of the person."""
        for words, there in ((["--window"], False), (["--no-browser"], True)):
            self.out = io.StringIO()
            thread, _ = self.run_first(*words)
            self.assertIn("Ctrl+C", self.out.getvalue())
            self.assertEqual("#once=" in self.out.getvalue(), there, words)
            self.assertNotIn("#key=", self.out.getvalue())
            with redirect_stdout(asked := io.StringIO()):
                cli.main(["app", "--no-browser"])
            self.leave(re.search(r"http://\S+", asked.getvalue())[0])
            thread.join(20)

    def test_no_browser_at_all(self):
        self.stand.registry.everyone = {}
        with patch.object(cli, "show_address", lambda address: False), redirect_stdout(self.out), redirect_stderr(told := io.StringIO()):
            self.assertEqual(cli.main(["app", "--window"]), 2)
        self.assertIn("no browser", told.getvalue())

    def test_the_box_knows_what_the_program_says(self):
        """The real sentences of `cli.py`. If one of them changes there, the box would only say that something did not work."""
        self.stand.registry.everyone = {}
        real, only = program.running, program.Only(self.place)
        self.addCleanup(only.give_back)

        def closed(_):
            raise PermissionError(13, "refused by the computer")
        changes = (patch("webbrowser.open", lambda address: False), patch.object(program, "running", lambda *given: real(*given, seconds=0.2)), patch.object(program.Only, "take", closed))
        for (begins, english, arabic), change in zip(program.KNOWN, changes, strict=True):
            if "gives no answer" in begins:
                only.take()
            with self.subTest(begins), change, patch.object(cli, "show_address", REAL_SHOW):
                for language, words in (("en", english), ("ar", arabic)):
                    desktop.put(self.place / "window.json", json.dumps({"language": language}).encode())
                    said = []
                    self.assertEqual(program.main([], tell=lambda title, text: said.append(text)), 2)
                    self.assertTrue(said[0].startswith(words), said)
            only.give_back()


class SilentTests(Folder):
    """What the Start menu starts has no console. A failure gets into the log and onto the screen."""

    def main(self, answer, language=""):
        said = []
        if language:
            (self.base / "window.json").write_text(json.dumps({"language": language}), encoding="utf-8")
        with patch.dict(os.environ, {"KAZPROOF_HOME": str(self.base)}), patch.object(cli, "main", answer), patch.object(sys, "stdout", None), patch.object(sys, "stderr", None):
            code = program.main([], tell=lambda title, text: said.append((title, text)))
        log = self.base / program.LOG
        return code, said, log.read_text(encoding="utf-8") if log.exists() else ""

    def test_all_is_well(self):
        seen = []

        def answer(words):
            seen.append(words)
            print("KazProof is open at http://127.0.0.1:1/#key=SECRET")
            return 0
        self.assertEqual(self.main(answer), (0, [], ""))  # The address with the key gets into no file.
        self.assertEqual(seen, [["app", "--window", "--idle", program.IDLE]])

    def test_a_refusal_and_a_defect(self):
        def refused(words):
            print("KazProof is open at http://127.0.0.1:1/#key=SECRET")
            print("kazproof: the disk is full", file=sys.stderr)
            return 2

        def broken(words):
            raise ImportError("a part is missing")

        def left(words):
            raise SystemExit("wrong option")
        for answer, code, words in ((refused, 2, "the disk is full"), (broken, 4, "ImportError: a part is missing"), (left, 4, "wrong option")):
            for language, title in (("en", "KazProof had to end"), ("ar", "توقف KazProof")):
                with self.subTest(words, language=language):
                    (self.base / program.LOG).unlink(missing_ok=True)
                    got, said, log = self.main(answer, language)
                    self.assertEqual((got, len(said), said[0][0]), (code, 1, title))
                    self.assertIn(words, said[0][1])
                    self.assertIn(str(self.base / program.LOG), said[0][1].replace("\u202c\n\u202a", ""))  # A long one stands on several lines in Arabic.
                    self.assertIn(words, log)
                    self.assertIn(f"ended with {code}", log)
                    self.assertNotIn("SECRET", log + said[0][1])

    def test_the_box_says_first_what_happened(self):
        """In the language of the window, with what to do. The sentence of the program follows, and in Arabic the box says that it is English."""
        def said(words, code=2):
            def answer(_):
                print(f"kazproof: {words}", file=sys.stderr)
                return code
            return answer

        def broken(problem):
            def answer(_):
                raise problem
            return answer
        cases = ((said("no browser could be started"), "Install Chrome or Edge", "ثبّت Chrome أو Edge"), (said("KazProof runs already and gives no answer. Wait two minutes"), "Wait two minutes", "انتظر دقيقتين"),
                 (said("the window could not be opened (No space left on device)"), "not let it open", "لم يسمح"), (broken(ModuleNotFoundError("No module named 'x'")), "Open its setup file", "افتح ملف تثبيته"),
                 (broken(KeyError("x")), "found a mistake in itself", "وجد KazProof خطأً في نفسه"), (said("something new\nin two lines"), "KazProof could not start", "تعذّر بدء KazProof"))
        for answer, english, arabic in cases:
            for language, words, before in (("en", english, "The words of the program:"), ("ar", arabic, "رسالة KazProof، بالإنجليزية:")):
                with self.subTest(words):
                    (_, text), = self.main(answer, language)[1]
                    first, _, rest = text.partition(before)
                    self.assertIn(words, first)
                    self.assertNotIn("\u202a", first)
                    if language == "ar":
                        self.assertNotRegex(re.sub("KazProof|Windows|Chrome|Edge", "", first), "[A-Za-z]")
                        for line in rest.split("\n"):  # Each English line, and the path, keeps its own direction.
                            self.assertEqual(bool(re.search("[A-Za-z]", re.sub("KazProof", "", line))), line.startswith("\u202a") and line.endswith("\u202c"), line)

    def test_the_box_says_nothing_twice(self):
        """In English, the words of the program can be the same sentence again. What Windows said is not in the first one, so it stays."""
        for reason, twice in (("KazProof runs already and gives no answer. Wait two minutes", True), ("the window could not be opened (No space left on device)", False), ("something new", False)):
            for language, head in (("en", "The words of the program:"), ("ar", "رسالة KazProof، بالإنجليزية:")):
                text = program.told(language, reason, Path("x.log"))[1]
                self.assertEqual(head not in text, twice and language == "en", text)
                self.assertIn("x.log", text)

    def test_a_long_path_between_arabic_lines(self):
        """A line that begins with the sign between two folders shows it at the wrong end."""
        path = PureWindowsPath("C:/Users/Somebody with a very long name/AppData/Local/KazProof/window.log")
        lines = [x.strip("\u202a\u202c") for x in program.told("ar", "x", path)[1].partition("هذا الملف:\n")[2].split("\n")]
        self.assertEqual("".join(lines), str(path))
        self.assertGreater(len(lines), 1)
        self.assertTrue(all(len(x) < 50 and not x.startswith("\\") for x in lines), lines)
        short = PureWindowsPath("C:/Users/Kim/AppData/Local/KazProof/window.log")
        self.assertIn(f"\u202a{short}\u202c", program.told("ar", "x", short)[1])

    def test_the_log_stays_small_and_ends_nothing(self):
        path = self.base / "x.log"
        path.write_bytes(b"x" * (program.LARGE + 1))
        log = program.Log(path)
        log.write("one\n")
        self.assertEqual(path.read_text(encoding="utf-8"), "one\n")
        program.Log(self.base).write("a folder is no file")
        self.assertEqual(log.write("two"), 3)

    def test_the_real_module(self):
        """In a program of its own, where the rest of KazProof cannot be loaded. The box is not shown here."""
        code = f"import sys; sys.path.insert(0, {str(ROOT / 'src')!r}); sys.modules['kazproof.interfaces.cli'] = None; from kazproof.interfaces.window import program; print(program.main([], tell=lambda *t: sys.__stdout__.write(ascii(t) + chr(10))))"
        done = subprocess.run([sys.executable, "-I", "-X", "utf8", "-c", code], capture_output=True, encoding="utf-8", env={**os.environ, "KAZPROOF_HOME": str(self.base)})
        self.assertEqual((done.stderr, done.stdout.splitlines()[-1]), ("", "4"))
        self.assertIn("kazproof.interfaces.cli", done.stdout)
        self.assertIn("Traceback", (self.base / program.LOG).read_text(encoding="utf-8"))


# What the other programs report about their console. They start one more, as `git.exe` does. `window` is 0 if none can appear.
TOLD = """import ctypes, json, subprocess, sys
kernel = ctypes.windll.kernel32
kernel.GetConsoleWindow.restype = ctypes.c_void_p
others = (ctypes.c_uint * 100)()
print(json.dumps({"window": kernel.GetConsoleWindow() or 0, "with": sorted(others[:kernel.GetConsoleProcessList(others, 100)])}), file=sys.stderr if "err" in sys.argv else sys.stdout, flush=True)
if "last" not in sys.argv:
    subprocess.run([sys.executable, "-I", "-c", sys.argv[1], sys.argv[1], *sys.argv[2:], "last"], stdin=subprocess.DEVNULL)
"""
ASKING = """import ctypes, json, os, subprocess, sys
from pathlib import Path
from unittest.mock import patch
from kazproof.assist import process
from kazproof.interfaces.window import computer
from kazproof.sources import git, programs
told, place = sys.argv[1], Path(sys.argv[2])
python = str(Path(sys.executable).with_name("python.exe"))
words = [python, "-I", "-c", told, told]
rows = lambda data: [json.loads(x) for x in data.decode().splitlines()]
answer = {"number": os.getpid(), "console": ctypes.windll.kernel32.GetConsoleCP() != 0, "flag": programs.unseen()}
answer["program"] = rows(process.Program(words, seconds=60, limit=10_000, env=process.environment(), cwd=place).run().out)
with patch.object(git, "_command", lambda root, *more: words):
    answer["git"] = rows(git.call(place)[1])
    real, begun = subprocess.Popen, []
    with patch.object(subprocess, "Popen", lambda *a, **k: begun.append(k) or real(*a, **k)):
        try:
            list(git.read_objects(place, ["0" * 40]))
        except Exception as problem:  # It is not Git, so its answer is none.
            answer["objects"] = type(problem).__name__
    answer["flags"] = [k["creationflags"] for k in begun]
answer["setup"] = rows(computer.run(words)[1].encode())
hide = subprocess.STARTUPINFO(dwFlags=subprocess.STARTF_USESHOWWINDOW, wShowWindow=0)
answer["without"] = rows(subprocess.run(words, stdin=subprocess.DEVNULL, capture_output=True, startupinfo=hide).stdout)
answer["found"] = git.call(place, "--version")[1].decode().strip() if programs.find("git") else ""
(place / "new.json").write_text(json.dumps(answer))
(place / "new.json").replace(place / "answer.json")
"""


class BlackWindowTests(Folder):
    """A program from the Start menu has no console. Each console program that it starts would get a new one, which appears for a moment."""

    def asked(self, name, **more):
        words = [str(Path(sys.executable).with_name(name)), "-c", ASKING, TOLD, str(self.base)]
        env = desktop.surroundings(PYTHONPATH=str(ROOT / "src"))
        if more:
            subprocess.run(words, env=env, timeout=120, check=True, **more)
        else:
            script = Unseen(words, env)
            try:
                self.assertEqual(script.ended(120), 0)
            finally:
                script.stop()
        return json.loads((self.base / "answer.json").read_text(encoding="utf-8"))

    @unittest.skipUnless(WINDOWS, "only Windows opens a window for each program")
    def test_without_a_console_nothing_appears(self):
        told = self.asked("pythonw.exe")
        self.assertFalse(told["console"])
        for way in ("program", "git", "setup"):
            with self.subTest(way):
                self.assertEqual([x["window"] for x in told[way]], [0, 0])
        self.assertEqual((told["objects"], told["flags"]), ("Incomplete", [programs.HIDDEN]))
        self.assertTrue(all(x["window"] for x in told["without"]), told["without"])  # The control: without the flag, a window comes.
        self.assertEqual(told["found"].partition(" version")[0], "git" if programs.find("git") else "")

    @unittest.skipUnless(WINDOWS, "only Windows opens a window for each program")
    def test_with_a_console_nothing_changes(self):
        """The programs share it, so that Ctrl+C reaches them as before."""
        told = self.asked("python.exe", creationflags=subprocess.CREATE_NEW_CONSOLE, startupinfo=subprocess.STARTUPINFO(dwFlags=subprocess.STARTF_USESHOWWINDOW, wShowWindow=0))
        self.assertEqual((told["console"], told["flag"], told["flags"]), (True, 0, [0]))
        for way in ("program", "git", "without"):
            with self.subTest(way):
                self.assertTrue(all(told["number"] in x["with"] for x in told[way]), told[way])

    def test_every_place_that_starts_a_program(self):
        """A new place without the flag would open a window that no other test sees."""
        places, wrong = 0, []
        for path in sorted((ROOT / "src/kazproof").rglob("*.py")):
            for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
                if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and isinstance(node.func.value, ast.Name):
                    called = f"{node.func.value.id}.{node.func.attr}"
                    if called in ("os.system", "os.popen") or called.startswith("os.spawn"):
                        wrong.append(f"{path.name}:{node.lineno}")
                    elif called in ("subprocess.run", "subprocess.Popen", "subprocess.call", "subprocess.check_call", "subprocess.check_output"):
                        places += 1
                        given = " ".join(ast.unparse(k.value) for k in node.keywords if k.arg == "creationflags" or k.arg is None)
                        if given == "group":  # `process.py` has a second flag there.
                            given = path.read_text(encoding="utf-8")
                            given = given[given.index("group ="):].partition("\n")[0]
                        if not re.search(r"unseen\(\)|\bHIDDEN\b|CREATE_NO_WINDOW", given):
                            wrong.append(f"{path.name}:{node.lineno}")
        self.assertEqual(wrong, [])
        self.assertGreaterEqual(places, 7)

    def test_other_systems_need_no_flag(self):
        with patch.object(sys, "platform", "linux"):
            self.assertEqual(programs.unseen(), 0)


# The setup -----------------------------------------------------------------------------------------

PACK = setup.Package(VERSION, PACKAGE, b"the package", b"the icon", b"the whole file")
OLD = setup.Package("0.0.9", "kazproof-0.0.9-py3-none-any.whl", b"an older package", b"an older icon", b"an older file")


class SetupCase(Folder):
    def setUp(self):
        super().setUp()
        self.stand = Stand(self.base)
        (self.base / "settings/window.json").write_bytes(SETTINGS)
        desktop.put(self.base / "documents/project.toml", b"a project")
        self.at = setup.Layout(self.stand.computer)

    def put(self, package=PACK, wish=setup.Wish(True, True), **given):
        self.stand.says = f"kazproof {package.version}"
        steps = []
        setup.install(self.stand.computer, package, wish, steps.append, **given)
        return steps


class InstallTests(SetupCase):
    def test_the_plan_changes_nothing_and_is_kept(self):
        before = self.stand.everything()
        plan = setup.plan(self.stand.computer, setup.Wish(True, True))
        self.assertEqual(self.stand.everything(), before)
        self.assertEqual(self.stand.ran, [])
        self.assertEqual(self.put(), ["folder", "env", "package", "try", "keep", "menu", "desktop", "command", "entry", "done"])
        after = self.stand.everything()
        self.assertEqual({k: after[k] for k in before if k not in ("Programs", "registry")}, {k: v for k, v in before.items() if k != "registry"})
        promised = [Path(path) for _, path in plan["makes"] if path]
        for new in set(after) - set(before) - {"Programs"}:
            self.assertTrue(any((self.base / new).is_relative_to(p) for p in promised), new)
        self.assertEqual([p for p in promised if not p.exists()], [])

    def test_what_is_made(self):
        self.put()
        self.assertEqual(json.loads(self.at.list.read_bytes()), {"version": 1, "way": "setup", "program": VERSION, "parts": list(setup.PARTS), "done": True})
        for link in self.at.links.values():
            target, arguments, picture, _ = json.loads(link.read_bytes())
            self.assertEqual((target, arguments, picture), (setup.black(), f'/d /c ""{self.at.keep}" --start -E -P -m {program.MODULE}"', str(self.at.icon)))
        self.assertEqual(self.stand.registry.read("Environment", "Path"), (f"{self.at.bin};{PATH}", computer.EXPANDED))
        self.assertEqual([p.name for p in self.at.bin.iterdir()], ["kazproof.exe"])
        entry = {k: v for k, (v, _) in self.stand.registry.values(setup.KEY).items()}
        self.assertEqual((entry["DisplayName"], entry["DisplayVersion"], entry["InstallLocation"]), ("KazProof", VERSION, str(self.at.root)))
        self.assertTrue(entry["UninstallString"].endswith(f'\\System32\\cmd.exe" /d /c ""{self.at.keep}" --remove"'), entry["UninstallString"])
        self.assertEqual(self.at.keep.read_bytes(), PACK.whole)
        self.assertEqual(self.stand.told, 1)
        self.assertEqual([p.name for p in self.at.root.iterdir() if p.name.startswith("env-")], [])

    def test_nothing_is_downloaded(self):
        self.put()
        pip, = [w for w in self.stand.ran if "install" in w]
        self.assertTrue({"--no-index", "--no-deps"} <= set(pip))
        self.assertTrue(pip[-1].endswith(PACKAGE))
        self.assertFalse(Path(pip[-1]).exists())
        given = computer.surroundings({"PIP_INDEX_URL": "http://evil.example", "pythonpath": "x", "PYTHONHOME": "y", "Virtual_Env": "z", "Path": "p", "TEMP": "t"})
        self.assertEqual({k: v for k, v in given.items() if k in ("PIP_INDEX_URL", "pythonpath", "PYTHONHOME", "Virtual_Env", "Path", "TEMP", "PIP_NO_INDEX")}, {"Path": "p", "TEMP": "t", "PIP_NO_INDEX": "1"})

    def test_a_failure_at_any_step_undoes_everything(self):
        """On an empty computer, and over an older version that keeps working."""
        def breaks(step):
            def link(folder):
                self.stand.broken_link = folder

            def ran(word):
                self.stand.fails = word

            def value(name):
                self.stand.registry.fails = name
            return {"env": lambda: ran("venv"), "package": lambda: ran(PACKAGE), "try": lambda: ran("--version"), "menu": lambda: link("menu"), "desktop": lambda: link("desktop"), "command": lambda: value("Path"), "entry": lambda: value("EstimatedSize")}[step]()
        for old in (None, setup.Wish(True, True), setup.Wish(False, False)):
            if old:
                self.put(OLD, old)
            for step in ("env", "package", "try", "menu", "desktop", "command", "entry"):
                if step == "command" and old == setup.Wish(True, True):
                    continue  # It is on the Path already.
                with self.subTest(step, old=old):
                    before = self.stand.everything()
                    breaks(step)
                    with self.assertRaises(setup.Failed) as caught:
                        self.put()
                    self.stand.fails = self.stand.broken_link = self.stand.registry.fails = ""
                    self.assertEqual((caught.exception.step, caught.exception.left), (step, []))
                    self.assertTrue(caught.exception.detail)
                    self.assertEqual(self.stand.everything(), before)

    def test_another_version_answers(self):
        before = self.stand.everything()
        self.stand.says = "kazproof 9.9"
        with self.assertRaises(setup.Failed) as caught:
            setup.install(self.stand.computer, PACK)
        self.assertEqual(caught.exception.step, "try")
        self.assertIn("9.9", caught.exception.detail)
        self.assertEqual(self.stand.everything(), before)

    def test_a_defect_or_ctrl_c_also_undoes(self):
        before = self.stand.everything()
        for problem in (KeyboardInterrupt, ZeroDivisionError):
            def tell(step):
                if step == "entry":
                    raise problem
            self.assertRaises(problem, setup.install, self.stand.computer, PACK, setup.Wish(True, True), tell)
            self.assertEqual(self.stand.everything(), before)

    def test_what_cannot_be_undone_is_told(self):
        self.stand.registry.fails = "EstimatedSize"
        real = setup.away

        def stuck(path):
            if path == self.at.env:
                raise PermissionError(13, "in use")
            real(path)
        with patch.object(setup, "away", stuck), self.assertRaises(setup.Failed) as caught:
            self.put()
        self.assertTrue(any(str(self.at.env) in x for x in caught.exception.left))
        self.assertFalse(self.at.links["menu"].exists())

    def test_what_could_not_be_undone_is_no_dead_end(self):
        """A virus scanner held a file for longer than the setup waits. The next setup puts it in order, and does not take the rest for somebody else's files."""
        real = setup.away
        for old in (None, OLD):
            with self.subTest(old=old):
                if old:
                    self.put(old)
                self.stand.registry.fails = "EstimatedSize"
                with patch.object(setup, "away", lambda path: real(path) if path != self.at.env else (_ for _ in ()).throw(PermissionError(13, "in use"))), self.assertRaises(setup.Failed) as caught:
                    self.put()
                self.assertTrue(caught.exception.left)
                self.assertFalse(setup.listing(self.stand.computer).done)
                self.stand.fails = "venv"  # If the next try goes wrong as well, the older version is back.
                self.assertRaises(setup.Failed, self.put)
                self.stand.fails = ""
                if old:
                    self.assertEqual((self.at.env / "Scripts/kazproof.exe").read_bytes(), old.data[:40])
                self.put()
                self.assertEqual(setup.listing(self.stand.computer), setup.Listing("setup", VERSION, setup.PARTS, True))
                self.assertEqual(sorted(p.name for p in self.at.root.iterdir()), ["KazProof.ico", "bin", "env", "installed.json", "setup.cmd"])
                self.assertEqual(setup.remove(self.stand.computer), [])

    @unittest.skipUnless(WINDOWS, "elsewhere a file that is open can be deleted")
    def test_a_virus_scanner_looks_at_the_package(self):
        held, real = [], self.stand.run

        def run(words, **given):
            if "install" in map(str, words):
                held.append(open(words[-1], "rb"))
            return real(words, **given)
        self.stand.computer.run = run
        self.addCleanup(lambda: [shutil.rmtree(Path(x.name).parent) for x in held if not x.close()])
        self.put()
        self.assertTrue(setup.listing(self.stand.computer).done)

    def test_a_newer_version_keeps_projects_and_settings(self):
        self.put(OLD, setup.Wish(False, True))
        (self.base / "settings/browser").mkdir()
        self.put(PACK, setup.Wish(False, True))
        self.assertEqual((self.base / "settings/window.json").read_bytes(), SETTINGS)
        self.assertEqual((self.base / "documents/project.toml").read_bytes(), b"a project")
        self.assertEqual(setup.listing(self.stand.computer).program, VERSION)
        self.assertEqual(self.stand.registry.read(setup.KEY, "DisplayVersion")[0], VERSION)
        self.assertEqual(self.stand.registry.read("Environment", "Path")[0].count(str(self.at.bin)), 1)

    def test_wishes_can_change(self):
        self.put()
        plan = setup.plan(self.stand.computer, setup.Wish(False, False))
        self.assertEqual([name for name, _ in plan["drops"]], ["windows.plan.nodesktop", "windows.plan.nocommand"])
        self.put(PACK, setup.Wish(False, False))
        self.assertFalse(self.at.links["desktop"].exists() or self.at.bin.exists())
        self.assertEqual(self.stand.registry.read("Environment", "Path"), (PATH, computer.EXPANDED))
        self.assertEqual(setup.known(PACK, self.stand.computer)["wish"], setup.Wish(False, False))
        self.assertTrue(self.at.links["menu"].exists())

    def test_the_computer_went_off_in_the_middle(self):
        self.put(OLD)
        good = self.stand.everything()
        self.at.env.rename(self.at.before)  # The old version was moved aside, and the new one is half there.
        desktop.put(self.at.env / "Scripts/half", b"")
        self.at.list.write_bytes(setup._written(setup.Listing(setup.SETUP, VERSION, setup.PARTS, False)))
        with self.subTest("removal"):
            kept = shutil.copytree(self.base, self.base.with_name(self.base.name + "-copy"))
            other = Stand(kept)
            self.assertEqual(setup.remove(other.computer), [])
            self.assertFalse(other.computer.programs.exists())
            shutil.rmtree(kept)
        self.stand.fails = "venv"  # Even if the next try goes wrong, the old version is back.
        self.assertRaises(setup.Failed, self.put)
        self.stand.fails = ""
        self.assertEqual((self.at.env / "Scripts/kazproof.exe").read_bytes(), good["Programs/KazProof/env/Scripts/kazproof.exe"])
        self.put()
        self.assertTrue(setup.listing(self.stand.computer).done)
        self.assertEqual(sorted(p.name for p in self.at.root.iterdir()), ["KazProof.ico", "bin", "env", "installed.json", "setup.cmd"])

    def test_a_script_of_an_earlier_version_goes(self):
        for act in (self.put, lambda: setup.remove(self.stand.computer)):
            self.put(OLD)
            self.at.former.write_bytes(b"@echo off")
            act()
            self.assertFalse(self.at.former.exists())

    def test_the_removal_of_an_older_setup_finds_everything(self):
        """It deletes the names that the first version of the setup knew. A new part has to lie in one of them, or it stays behind for ever."""
        self.put()
        window = program.Only(self.stand.computer.settings)
        self.assertTrue(window.take())
        self.addCleanup(window.give_back)
        home.Home(self.stand.computer.settings).set(person="Rana")
        program.note(self.stand.computer.settings, port=1, secret="x")
        window.give_back()
        self.assertLessEqual({p.name for p in self.at.root.iterdir()}, {"env", "setup.cmd", "KazProof.ico", "installed.json", "bin"})
        self.assertEqual([p.name for p in self.at.bin.iterdir()], ["kazproof.exe"])
        self.assertLessEqual({p.name for p in self.stand.computer.settings.iterdir()}, {"window.json", "window.json.unread", "backups.json", "permissions", "window.lock", "running.json", "window.log", "browser"})

    def test_the_power_goes_at_any_step(self):
        """Whatever is there then, the setup can begin again, and the removal finds everything."""
        for old in (None, OLD):
            for wanted in ("env", "package", "try", "keep", "menu", "desktop", "command", "entry", "done"):
                with self.subTest(wanted, old=old):
                    if old:
                        self.put(old, setup.Wish(False, True))
                    kept = []

                    def tell(step):
                        if step == wanted:
                            for name in ("again", "gone"):
                                place = self.base.with_name(f"{self.base.name}-{name}")
                                self.addCleanup(shutil.rmtree, place, ignore_errors=True)
                                shutil.copytree(self.base, place, ignore=shutil.ignore_patterns("window.lock"))
                                kept.append(Stand(place))
                                kept[-1].registry.held = {k: (str(v[0]).replace(str(self.base), str(place)), v[1]) for k, v in self.stand.registry.held.items()}
                    self.stand.says = f"kazproof {VERSION}"
                    setup.install(self.stand.computer, PACK, setup.Wish(True, True), tell)
                    again, gone = kept
                    setup.install(again.computer, PACK, setup.Wish(True, True))
                    self.assertEqual(setup.listing(again.computer), setup.Listing("setup", VERSION, setup.PARTS, True))
                    self.assertEqual(sorted(p.name for p in again.computer.programs.iterdir()), ["KazProof.ico", "bin", "env", "installed.json", "setup.cmd"])
                    self.assertEqual(setup.remove(gone.computer), [])
                    self.assertEqual({k: v for k, v in gone.everything().items() if k not in ("Programs", "registry")}, {k: v for k, v in self.stand.everything().items() if not k.startswith(("Programs", "menu/", "desktop/", "registry")) and k != "settings/window.lock"})
                    self.assertEqual(gone.registry.held, {("Environment", "Path"): (PATH, computer.EXPANDED)})
                    self.assertEqual(setup.remove(self.stand.computer), [])
                    for one in kept:
                        shutil.rmtree(one.base)

    def test_what_belongs_to_others_stays(self):
        own = json.dumps(["C:/other.exe", "", "", ""]).encode()
        self.at.links["menu"].write_bytes(own)
        before = self.stand.everything()
        with self.assertRaises(setup.Refused) as caught:
            self.put()
        self.assertEqual(caught.exception.name, "windows.foreign")
        self.assertEqual(self.stand.everything(), before)
        self.at.links["menu"].unlink()
        desktop.put(self.at.root / "letter.txt", b"mine")
        with self.assertRaises(setup.Refused) as caught:
            self.put()
        self.assertEqual(caught.exception.name, "windows.occupied")
        self.assertEqual((self.at.root / "letter.txt").read_bytes(), b"mine")

    def test_an_open_window_is_not_replaced(self):
        self.put(OLD)
        before = self.stand.everything()
        real = Path.rename

        def held(path, target):
            if path == self.at.env:
                raise PermissionError(13, "in use")
            return real(path, target)
        acts = (self.put, lambda: setup.remove(self.stand.computer), lambda: setup.remove(self.stand.computer, True))
        with patch.object(Path, "rename", held), patch.object(setup.time, "sleep"):  # A command still works with these files.
            for act in acts:
                with self.assertRaises(setup.Refused) as caught:
                    act()
                self.assertEqual(caught.exception.name, "windows.open")
                self.assertEqual(self.stand.everything(), before)
        window = program.Only(self.stand.computer.settings)
        self.assertTrue(window.take())
        for act in acts:
            with self.assertRaises(setup.Refused) as caught:
                act()
            self.assertEqual(caught.exception.name, "windows.open")
        window.give_back()
        self.assertEqual({k: v for k, v in self.stand.everything().items() if k != "settings/window.lock"}, before)

        def tell(step):  # Nobody can open it while its files are exchanged.
            if step != "done":
                self.assertFalse(program.Only(self.stand.computer.settings).take(), step)
        self.stand.says = "kazproof 0.0.9"
        setup.install(self.stand.computer, OLD, setup.Wish(), tell)
        self.assertEqual(setup.remove(self.stand.computer, True), [])
        self.assertFalse(self.stand.computer.settings.exists())

    def test_reasons_not_to_begin(self):
        self.stand.computer.windows = False
        self.assertRaisesRegex(setup.Refused, "only on Windows", setup.install, self.stand.computer, PACK)
        self.stand.computer.windows, self.stand.computer.python = True, Path("C:/Program Files/WindowsApps/PythonSoftwareFoundation/python.exe")
        self.assertRaisesRegex(setup.Refused, "Microsoft Store", setup.install, self.stand.computer, PACK)
        self.assertFalse(self.stand.computer.programs.exists())

    def test_started_with_the_password_of_somebody_else(self):
        """An administrator typed a password. KazProof would then be in the Start menu of the administrator, and the person would not find it."""
        before = self.stand.everything()
        for accounts, refused in ((("Chief", "Kim"), True), (("Kim", "KIM"), False), (("Kim", ""), False), (("", "Kim"), False), (("Kim-with-a-very-long-n", "Kim-with-a-very-long"), False)):
            with self.subTest(accounts):
                self.stand.computer.accounts = lambda accounts=accounts: accounts
                if not refused:
                    setup.check(self.stand.computer)
                    continue
                with self.assertRaises(setup.Refused) as caught:
                    self.put()
                self.assertEqual((caught.exception.name, caught.exception.values), ("windows.account", {"person": "Kim", "other": "Chief"}))
                self.assertEqual((self.stand.everything(), self.stand.ran), (before, []))

    @unittest.skipUnless(WINDOWS, "only Windows tells it in this way")
    def test_the_accounts_of_this_computer(self):
        """The test itself was started by whoever is signed in, or by a service, where nobody is."""
        runs, signed = computer.accounts()
        self.assertEqual(runs.casefold(), os.environ["USERNAME"].casefold())
        session = ctypes.c_ulong()
        self.assertTrue(ctypes.windll.kernel32.ProcessIdToSessionId(os.getpid(), ctypes.byref(session)))
        self.assertIn(signed.casefold(), (runs.casefold(),) if session.value else (runs.casefold(), ""))  # Only services are in number 0. An empty name anywhere else would let every account through.

    def test_a_folder_whose_name_windows_would_change(self):
        """`A %OS% B` is a possible name of a person. Windows puts the value of the variable into the link and the entry, so they would lead to a folder that does not exist."""
        for name, change in (("A %OS% B", "%OS%"), ("%os%", "%os%"), ("100% a %OS%", "%OS%"), ("%cd%", "%cd%"), ("100% Kim", ""), ("%Kim%", ""), ("A $OS B", "")):
            with self.subTest(name):
                stand = Stand(self.base / name)
                stand.computer.environ = {"OS": "Windows_NT"}
                before = stand.everything()
                if not change:
                    setup.install(stand.computer, PACK)
                    self.assertTrue(setup.listing(stand.computer).done)
                    continue
                with self.assertRaises(setup.Refused) as caught:
                    setup.install(stand.computer, PACK)
                self.assertEqual((caught.exception.name, caught.exception.values, caught.exception.detail), ("windows.percent", {"word": change}, str(stand.computer.programs)))
                self.assertIn(change, caught.exception.told("ar"))
                self.assertEqual((stand.everything(), stand.ran), (before, []))


@unittest.skipUnless(WINDOWS, "only Windows compares the folders of a Path in this way, and nothing else has such a Path")
class PathTests(SetupCase):
    """The Path of a person holds the places of all their programs. Nothing of it may be lost."""

    def test_forms_of_the_path(self):
        own = str(self.at.bin)
        for held, after, removed in ((None, (own, 2), ("", 2)), (("", 1), (own, 1), ("", 1)), (("C:\\A;", 1), (f"{own};C:\\A", 1), ("C:\\A", 1)), ((f"C:\\A;{own}\\;C:\\B", 2), (f"C:\\A;{own}\\;C:\\B", 2), ("C:\\A;C:\\B", 2)),
                                     (('"C:\\With;Sign";%X%', 2), (f'{own};"C:\\With;Sign";%X%', 2), ('"C:\\With;Sign";%X%', 2))):
            with self.subTest(held):
                self.stand.registry.held = {("Environment", "Path"): held} if held else {}
                self.put(PACK, setup.Wish(False, True))
                self.assertEqual(self.stand.registry.read("Environment", "Path"), after)
                self.assertEqual(setup.remove(self.stand.computer), [])
                self.assertEqual(self.stand.registry.read("Environment", "Path"), removed)


    def older(self, *more, everybody=False):
        """A KazProof that came with pip into a Python whose folder is on the Path."""
        path = self.base / "Python/Scripts/kazproof.exe"
        desktop.put(path, b"an older one")
        held = (f"{path.parent}\\;C:\\A", computer.EXPANDED)
        if everybody:
            self.stand.registry.everyone[setup.EVERYBODY, "Path"] = held
        else:
            self.stand.registry.held["Environment", "Path"] = held
        return path

    def test_over_a_kazproof_that_came_with_pip(self):
        """The command has to start the new one, as the setup says. After the removal the older one answers again, and nothing of it was touched."""
        older, here = self.older(), self.stand.computer
        self.assertEqual(setup.answers(here), older)
        self.assertIn(("windows.plan.other", str(older)), setup.plan(here, setup.Wish(False, True))["stays"])
        self.assertIn(("windows.plan.otherstays", str(older)), setup.plan(here, setup.Wish(False, False))["stays"])
        self.put(PACK, setup.Wish(False, True))
        self.assertEqual(setup.answers(here), self.at.command)
        self.assertNotIn("windows.plan.other", [n for n, _ in setup.plan(here, setup.Wish(False, True))["stays"]])
        self.stand.registry.held["Environment", "Path"] = (f"{older.parent};{self.at.bin}", computer.EXPANDED)  # Another installer put its folder first.
        self.put(PACK, setup.Wish(False, True))
        self.assertEqual(setup.answers(here), self.at.command)
        self.assertEqual(setup.remove(here), [])
        self.assertEqual((setup.answers(here), older.read_bytes()), (older, b"an older one"))

    def test_one_that_everybody_has_comes_first(self):
        """Windows looks there before it looks into the folders of a person, and only an administrator can change that. The setup has to say so."""
        older, here = self.older(everybody=True), self.stand.computer
        self.assertIn(("windows.plan.otherstays", str(older)), setup.plan(here, setup.Wish(False, True))["stays"])
        self.put(PACK, setup.Wish(False, True))
        self.assertEqual(setup.answers(here), older)
        with patch.object(setup, "running", lambda computer: (setup.SETUP, setup.Running(self.at.windowed, self.at.env / "Scripts/kazproof.exe", self.at.icon))):
            self.assertEqual({k: v for k, v in setup.state(here).items() if k in ("found", "another")}, {"found": str(older), "another": True})
            del self.stand.registry.everyone[setup.EVERYBODY, "Path"]
            self.assertEqual({k: v for k, v in setup.state(here).items() if k in ("found", "another")}, {"found": str(self.at.command), "another": False})


class RemovalTests(SetupCase):
    def test_exactly_what_was_made(self):
        before = self.stand.everything()
        self.put()
        shown = setup.removal(self.stand.computer)
        self.assertEqual([n for n, _ in shown["goes"]], ["windows.gone.env", "windows.gone.menu", "windows.gone.desktop", "windows.gone.command", "windows.gone.entry"])
        self.assertEqual(setup.remove(self.stand.computer), [])
        after = self.stand.everything()
        self.assertEqual(after.pop("Programs"), None)  # the folder of all programs of this person
        self.assertEqual(after, before)
        self.assertRaisesRegex(setup.Refused, "nothing to remove", setup.remove, self.stand.computer)

    def test_the_settings_only_if_wanted(self):
        self.put()
        place = self.stand.computer.settings
        desktop.put(place / "browser/Default/data", b"x")
        for name in (program.LOCK, program.LOG):
            (place / name).write_bytes(b"x")
        self.assertIn("windows.stays.settings", [n for n, _ in setup.removal(self.stand.computer)["stays"]])
        self.assertIn("windows.gone.settings", [n for n, _ in setup.removal(self.stand.computer, True)["goes"]])
        self.assertEqual(setup.remove(self.stand.computer, True), [])
        self.assertFalse(place.exists())
        self.assertEqual((self.base / "documents/project.toml").read_bytes(), b"a project")

    def test_the_settings_go_as_a_whole(self):
        """The window itself writes them here, and all have to go. A permission that stayed would count again after a new installation."""
        self.put()
        place, project = self.stand.computer.settings, self.base / "documents/real.toml"
        project.write_text(CONFIG.format(sources=source_toml("docs"), rules=""), encoding="utf-8")
        desktop.put(place / home.FILE, b"{")
        own = home.Home(place)
        own.remember(project)
        desktop.put(own.permissions_place(project), b"version = 1")
        own.set_aside(project)
        desktop.put(own.permissions_place(project), b"version = 1")
        self.assertEqual(sorted(p.name for p in place.iterdir()), ["permissions", "window.json", "window.json.lock", "window.json.unread"])
        self.assertEqual(setup.remove(self.stand.computer, True), [])
        self.assertFalse(place.exists())
        self.assertTrue(project.is_file())

    def test_every_file_of_the_settings_is_known(self):
        """An area that keeps one more file in the folder of the settings has to name it in `program.FILES`."""
        found = {}
        for path in sorted(Path(program.__file__).parent.rglob("*.py")):
            for name in re.findall(r"""(?<![\w.])(?:[\w.]+\.)?place / (f?"[^"]+"|[A-Z_]+\b)""", path.read_text(encoding="utf-8")):
                module = importlib.import_module(".".join(("kazproof", *path.relative_to(Path(kazproof.__file__).parent).with_suffix("").parts)))
                found[eval(name, vars(module))] = path.name
        self.assertLessEqual({home.FILE, f"{home.FILE}.unread", home.PERMISSIONS, program.LOCK, program.NOTE}, found.keys())  # The search works.
        self.assertEqual({n: p for n, p in found.items() if n not in program.FILES}, {})

    def test_other_files_stay_and_are_named(self):
        self.put()
        mine = [self.stand.computer.settings / "my list.txt", self.at.root / "letter.txt", self.at.bin / "other.exe"]
        for path in mine:
            path.write_bytes(b"mine")
        left = setup.remove(self.stand.computer, True)
        self.assertEqual({p.read_bytes() for p in mine}, {b"mine"})
        self.assertEqual(sorted(left), sorted([str(mine[0]), str(mine[1]), str(self.at.bin)]))

    def test_a_link_that_was_changed_is_not_ours(self):
        self.put()
        self.at.links["desktop"].write_bytes(own := json.dumps(["C:/other.exe", "", "", ""]).encode())
        self.assertNotIn("windows.gone.desktop", [n for n, _ in setup.removal(self.stand.computer)["goes"]])
        setup.remove(self.stand.computer)
        self.assertEqual(self.at.links["desktop"].read_bytes(), own)

    def test_a_list_that_somebody_changed(self):
        """It only names parts. No entry of it can lead the removal to another place."""
        target = self.base / "documents"
        for data in (b"", b"{", b"[]", b"null", json.dumps({"version": 1, "way": "setup", "program": "1", "parts": [str(target), "../../documents", {"a": 1}, *setup.PARTS], "done": True}).encode(),
                     json.dumps({"version": 9, "way": str(target), "program": 1, "parts": str(target), "done": 1}).encode()):
            with self.subTest(data[:40]):
                self.put()
                self.at.list.write_bytes(data)
                self.assertEqual(set(setup.listing(self.stand.computer).parts) - set(setup.PARTS), set())
                self.assertEqual(setup.remove(self.stand.computer), [])
                self.assertFalse(self.at.root.exists())
                self.assertEqual((target / "project.toml").read_bytes(), b"a project")

    def test_a_removal_that_did_not_end_can_be_repeated(self):
        self.put()
        real = Path.unlink

        def held(path, **given):
            if path == self.at.links["menu"]:
                raise PermissionError(13, "in use")
            return real(path, **given)
        with patch.object(Path, "unlink", held):
            left = setup.remove(self.stand.computer)
        self.assertEqual(len(left), 1)
        self.assertIn("menu", left[0])
        self.assertIsNotNone(self.stand.registry.values(setup.KEY))  # Windows still offers the removal,
        self.assertTrue(self.at.keep.exists())  # and the file for it is there.
        self.assertEqual(setup.remove(self.stand.computer), [])
        self.assertIsNone(self.stand.registry.values(setup.KEY))

    @unittest.skipUnless(hasattr(os, "symlink"), "no links between folders")
    def test_a_link_to_another_folder_is_not_followed(self):
        self.put()
        link = self.at.env / "elsewhere"
        if WINDOWS:
            subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(self.base / "documents")], check=True, capture_output=True)
        else:
            link.symlink_to(self.base / "documents", target_is_directory=True)
        self.assertEqual(setup.remove(self.stand.computer), [])
        self.assertEqual((self.base / "documents/project.toml").read_bytes(), b"a project")


class PartTests(SetupCase):
    """For somebody who installed KazProof with pip: `kazproof setup add` and `kazproof setup remove`."""

    def setUp(self):
        super().setUp()
        self.scripts = self.base / "pip/Scripts"
        for name in ("python.exe", "pythonw.exe", "kazproof.exe"):
            desktop.put(self.scripts / name, name.encode())
        self.runs = setup.Running(self.scripts / "pythonw.exe", self.scripts / "kazproof.exe", self.base / "pip/kazproof.ico")
        self.way = setup.PIP
        for one in (patch.object(setup, "running", lambda here: (self.way, self.runs)), patch.object(computer, "here", lambda: self.stand.computer), patch.object(setup.sys, "base_prefix", "C:/Python")):
            one.start()
            self.addCleanup(one.stop)

    def run_console(self, *words):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = cli.main(["setup", *words, "--json"])
        return code, json.loads(out.getvalue()) if out.getvalue() else None, err.getvalue()

    def test_adding_and_removing(self):
        before = self.stand.everything()
        self.assertEqual(self.run_console("show")[1]["result"]["parts"], {"start-menu": False, "desktop": False, "command": False})
        self.assertEqual(self.stand.everything(), before)
        for what in ("start-menu", "desktop", "command"):
            code, told, _ = self.run_console("add", what)
            self.assertEqual((code, told["result"]["there"], told["result"]["parts"][what]), (0, True, True))
            self.assertEqual(self.run_console("add", what)[0], 0)  # Once more changes nothing.
        self.assertEqual(json.loads(self.at.links["menu"].read_bytes())[0], str(self.runs.windowed))
        self.assertEqual(self.at.command.read_bytes(), b"kazproof.exe")
        self.assertEqual(self.stand.registry.read("Environment", "Path")[0], f"{self.at.bin};{PATH}")
        self.assertEqual(setup.listing(self.stand.computer), setup.Listing("pip", "", ("menu", "desktop", "command"), True))
        for what in ("command", "start-menu", "desktop"):
            code, told, _ = self.run_console("remove", what)
            self.assertEqual((code, told["result"]["there"]), (0, False))
        after = self.stand.everything()
        self.assertIsNone(after.pop("Programs"))
        self.assertEqual(after, before)
        self.assertEqual(self.run_console("remove", "desktop")[0], 0)

    def test_the_setup_takes_over(self):
        self.run_console("add", "desktop")
        self.assertFalse(setup.known(PACK, self.stand.computer)["there"])  # It is not an installation of the setup.
        self.put()
        self.assertIn(str(self.at.keep), json.loads(self.at.links["desktop"].read_bytes())[1])
        self.assertEqual(setup.listing(self.stand.computer).way, "setup")

    def test_refusals(self):
        before = self.stand.everything()
        for change, words in ((lambda: setattr(self, "way", setup.SOURCE), "from a folder"), (lambda: setattr(self.stand.computer, "windows", False), "only on Windows"), (lambda: setattr(self.stand.computer, "python", Path("C:/x/WindowsApps/python.exe")), "Microsoft Store"),
                              (lambda: self.runs.windowed.unlink(), "cannot start KazProof"), (lambda: setattr(self.stand, "fails", "import"), "cannot start KazProof")):
            with self.subTest(words):
                self.setUp()
                change()
                before = self.stand.everything()
                code, _, said = self.run_console("add", "start-menu")
                self.assertEqual(code, 2)
                self.assertIn(words, said)
                self.assertEqual(self.stand.everything(), before)
        self.setUp()
        self.runs.command.unlink()
        self.assertIn("kazproof.exe was not found", self.run_console("add", "command")[2])
        self.setUp()
        self.stand.broken_link = "menu"
        before = self.stand.everything()
        self.assertIn("refused by the shell", self.run_console("add", "start-menu")[2])
        self.assertEqual(self.stand.everything(), before)

    def test_a_link_that_would_lead_elsewhere(self):
        self.runs = setup.Running(self.base / "%OS%/pythonw.exe", None, self.runs.icon)
        desktop.put(self.runs.windowed, b"")
        self.stand.computer.environ = {"OS": "Windows_NT"}
        before = self.stand.everything()
        for what in ("start-menu", "desktop"):
            code, _, said = self.run_console("add", what)
            self.assertEqual(code, 2)
            self.assertIn("%OS%", said)
            self.assertEqual(self.stand.everything(), before)

    def test_how_it_came_here(self):
        with patch.object(setup, "running", REAL_RUNNING):
            way, runs = setup.running(self.stand.computer)
            self.assertIn(way, (setup.PIP, setup.SOURCE))
            self.assertEqual(runs.windowed.name, "pythonw.exe")
            self.at.env.mkdir(parents=True)
            with patch.object(sys, "prefix", str(self.at.env)):
                way, runs = setup.running(self.stand.computer)
            self.assertEqual((way, runs.windowed, runs.icon, runs.starter), (setup.SETUP, self.at.windowed, self.at.icon, None))
            self.at.keep.write_bytes(b"@echo off\r\nrem of an earlier version")
            with patch.object(sys, "prefix", str(self.at.env)):
                self.assertIsNone(setup.running(self.stand.computer)[1].starter)  # It would open the setup.
            self.at.keep.write_bytes(setup_file.script(VERSION))
            with patch.object(sys, "prefix", str(self.at.env)):
                self.assertEqual(setup.running(self.stand.computer)[1].starter, self.at.keep)


class PageTests(WindowCase):
    """The page below “What KazProof needs”, with the stand-in for the computer."""

    def setUp(self):
        super().setUp()
        self.stand = Stand(self.base / "computer")
        scripts = self.base / "pip/Scripts"
        for name in ("python.exe", "pythonw.exe", "kazproof.exe"):
            desktop.put(scripts / name, name.encode())
        self.runs = setup.Running(scripts / "pythonw.exe", scripts / "kazproof.exe", self.base / "pip/kazproof.ico")
        self.way = setup.PIP
        for one in (patch.object(setup, "running", lambda here: (self.way, self.runs)), patch.object(computer, "here", lambda: self.stand.computer), patch.object(setup.sys, "base_prefix", "C:/Python"), patch.object(setup, "find", lambda name: None)):
            one.start()
            self.addCleanup(one.stop)

    def console(self, *words):
        with redirect_stdout(out := io.StringIO()):
            cli.main(["setup", *words, "--json"])
        return json.loads(out.getvalue())

    def test_the_console_gives_the_same(self):
        self.assertEqual(self.ask("windows.show"), self.console("show"))
        for what in ("start-menu", "desktop", "command"):
            for word in ("add", "remove"):
                told = self.job(f"windows.{word}", what=what, language="ar")
                self.assertEqual(told["state"], "done", told)
                self.assertEqual(told["outcome"], self.console(word, what))
                self.assertEqual(self.stand.computer.menu.joinpath("KazProof.lnk").exists(), (what, word) == ("start-menu", "add"))

    def test_a_refusal_in_the_language_of_the_page(self):
        self.way = setup.SOURCE
        for language, words in (("en", "runs from a folder"), ("ar", "يعمل من مجلد")):
            told = self.job("windows.add", state="failed", what="desktop", language=language)
            self.assertIn(words, told["error"])
        self.assertFalse(self.call("/api/start/windows.add", what="../x")["ok"])
        self.assertFalse(self.call("/api/start/windows.add", what="desktop", folder="C:/x")["ok"])

    @unittest.skipUnless(CHROME, "no browser")
    def test_in_a_browser(self):
        said = json.loads((server.WEB / "texts/windows.en.json").read_text(encoding="utf-8"))
        with Browser() as b:
            b.open(self.window.address("/needs/program"))
            b.wait("document.body.dataset.ready && !!document.querySelector('[data-part]')")
            self.assertNotIn("once", b.js("location.href"))
            self.assertNotIn(self.window.key, b.js("location.href"))
            self.assertEqual(self.window.entered, 1)
            self.assertIn(said["windows.here.menu.no"], b.text("main"))
            b.click("[data-part=start-menu] button", said["windows.here.menu.add"])
            b.wait("!!document.querySelector('dialog[open]')")
            self.assertIn(str(self.stand.computer.menu / "KazProof.lnk"), b.text("dialog"))
            self.assertFalse((self.stand.computer.menu / "KazProof.lnk").exists())  # Nothing happens before the click.
            b.click("dialog button", said["windows.cancel"])
            self.assertFalse((self.stand.computer.menu / "KazProof.lnk").exists())
            b.click("[data-part=start-menu] button", said["windows.here.menu.add"])
            b.click("dialog button.primary", said["windows.here.add"])
            b.wait(f"document.querySelector('main').innerText.includes({json.dumps(said['windows.here.menu.yes'])})")
            self.assertTrue((self.stand.computer.menu / "KazProof.lnk").exists())
            b.click("[data-part=start-menu] button", said["windows.here.menu.remove"])
            b.wait(f"document.querySelector('main').innerText.includes({json.dumps(said['windows.here.menu.no'])})")
            self.assertFalse((self.stand.computer.menu / "KazProof.lnk").exists())
            self.assertIn("-m pip uninstall kazproof", b.text("main"))
            for language in ("en", "ar"):
                self.home.set(language=language, look="light" if language == "ar" else "dark")
                b.open("about:blank")
                b.open(self.window.address("/needs/program"))
                b.wait(f"document.body.dataset.ready && document.documentElement.lang === '{language}' && !!document.querySelector('[data-part]')")
                for width in (1280, 400):
                    b.size(width)
                    self.assertLessEqual(b.js("document.documentElement.scrollWidth"), width)
                    if place := os.environ.get("KAZPROOF_PICTURES"):
                        b.picture(Path(place, f"page-{language}-{width}.png"))
                b.size(1280)
            older = self.base / "older/kazproof.exe"
            desktop.put(older, b"")
            self.stand.registry.everyone[setup.EVERYBODY, "Path"] = (str(older.parent), 1)
            b.js("location.hash = '/'")
            b.js("location.hash = '/needs/program'")
            b.wait(f"document.querySelector('[data-part=command]')?.innerText.includes({json.dumps(str(older))})")
            self.assertIn(json.loads((server.WEB / "texts/windows.ar.json").read_text(encoding="utf-8"))["windows.here.command.another"], b.text("[data-part=command]"))
            self.way = setup.SETUP
            b.js("location.hash = '/'")
            b.js("location.hash = '/needs/program'")
            b.wait("document.querySelector('main').innerText.includes('Windows')")
            self.assertNotIn("pip", b.text("main"))
            self.stand.computer.windows = False
            b.js("location.hash = '/'")
            b.wait("!document.querySelector('[data-part]')")
            b.js("location.hash = '/needs/program'")
            b.wait("document.querySelector('main').innerText.includes('kazproof app --window')")
            self.assertEqual(b.js("document.querySelectorAll('[data-part]').length"), 0)
            self.assertEqual(b.errors, [])

    @unittest.skipUnless(CHROME, "no browser")
    def test_an_address_that_was_used(self):
        """Somebody who reads the command line later comes to a page that knows nothing, and it says so."""
        address = self.window.address()
        with Browser() as b:
            b.open(address)
            b.wait("document.body.dataset.ready")
            key = b.js("sessionStorage.getItem('key')")
            self.assertEqual(key, self.window.key)
        with Browser() as b:
            b.open(address)
            b.wait("document.body.dataset.ready")
            self.assertFalse(b.js("sessionStorage.getItem('key')"))
            self.assertIn("kazproof app", b.text())
            self.assertEqual(self.window.entered, 1)


# The window of the setup, on a desktop that nobody sees --------------------------------------------

@unittest.skipUnless(WINDOWS, "the setup is for Windows")
class SetupWindowTests(SetupCase):
    def words(self, root):
        import tkinter as tk
        found = []

        def look(widget):
            for child in widget.winfo_children():
                if isinstance(child, tk.Label) and str(child.cget("text")) or child.winfo_class() == "TButton":
                    found.append((str(child.cget("text")).strip("\u202b\u202c"), child))
                look(child)
        look(root)
        return found

    def press(self, window, name):
        wanted = window.t(name)
        button, = [w for text, w in self.words(window.root) if text == wanted and w.winfo_class() == "TButton"]
        button.invoke()

    def told(self, window, name, **values):
        said = " ".join(text.replace("\u202b", "").replace("\u202c", "").replace("\n", " ") for text, _ in self.words(window.root))
        self.assertNotRegex(said, r"windows\.[a-z]|[{}]")
        self.assertIn(window.t(name, **values), said)
        root = window.root
        root.update()
        for text, widget in self.words(root):  # Nothing stands outside of the window.
            self.assertGreaterEqual(widget.winfo_rootx(), root.winfo_rootx(), text)
            self.assertLessEqual(widget.winfo_rootx() + widget.winfo_reqwidth(), root.winfo_rootx() + root.winfo_width() + 1, text)

    def walk(self, language):
        import tkinter as tk
        from kazproof.interfaces.window import setup_window
        (self.base / "settings/window.json").write_text(json.dumps({"language": language, "look": "dark" if language == "ar" else "light"}), encoding="utf-8")
        pack = setup.Package(VERSION, PACKAGE, b"the package", (server.WEB / "kazproof.ico").read_bytes(), b"the whole file")
        root = tk.Tk()
        try:
            window = setup_window.Window(root, self.stand.computer, pack, threaded=False)
            before = self.stand.everything()
            self.told(window, "windows.install.title")
            window.desktop.set(True)
            window.draw()
            self.told(window, "windows.plan.desktop")
            self.assertEqual(self.stand.everything(), before)
            self.stand.fails = "venv"
            self.press(window, "windows.go.install")
            self.told(window, "windows.failed", step=window.t("windows.step.env"))
            self.told(window, "windows.undone")
            self.assertEqual(self.stand.everything(), before)
            self.stand.fails = ""
            self.press(window, "windows.go.again")
            self.press(window, "windows.go.install")
            self.told(window, "windows.done.title")
            self.assertEqual(setup.listing(self.stand.computer).parts, setup.PARTS)
            window.speak("en" if language == "ar" else "ar")
            self.told(window, "windows.done.remove")
            window.speak(language)
            self.press(window, "windows.go.open")
            self.assertEqual(self.stand.started, [[str(self.at.windowed), "-E", "-P", "-m", program.MODULE]])
            root = tk.Tk()
            window = setup_window.Window(root, self.stand.computer, pack, threaded=False)
            self.told(window, "windows.again.same")
            self.press(window, "windows.go.remove")
            self.told(window, "windows.remove.title")
            window.settings.set(True)
            window.draw()
            self.told(window, "windows.gone.settings")
            self.press(window, "windows.go.delete")
            self.told(window, "windows.removed.title")
            self.assertFalse(self.at.root.exists() or self.stand.computer.settings.exists())
            self.press(window, "windows.close")
            root = tk.Tk()
            window = setup_window.Window(root, self.stand.computer, pack, removing=True, threaded=False)
            self.told(window, "windows.nothing")
            root.event_generate("<Escape>")
        finally:
            try:
                root.destroy()
            except tk.TclError:
                pass

    def test_in_english(self):
        desktop.unseen(lambda: self.walk("en"))

    def test_in_arabic(self):
        desktop.unseen(lambda: self.walk("ar"))

    def shown(self, removing=False):
        import tkinter as tk
        from kazproof.interfaces.window import setup_window
        return setup_window.Window(tk.Tk(), self.stand.computer, setup.Package(VERSION, PACKAGE, b"the package", (server.WEB / "kazproof.ico").read_bytes(), b"the whole file"), removing=removing, threaded=False)

    def test_what_no_second_try_can_change(self):
        """Another account, or a folder that Windows would misread. The window offers only to close it."""
        def look():
            for change, name, values in ((lambda: setattr(self.stand.computer, "accounts", lambda: ("Chief", "Kim")), "windows.account", {"person": "Kim", "other": "Chief"}),
                                         (lambda: setattr(self.stand, "computer", Stand(self.base / "A %OS% B").computer) or setattr(self.stand.computer, "environ", {"OS": "x"}), "windows.percent", {"word": "%OS%"})):
                change()
                for language in ("en", "ar"):
                    window = self.shown()
                    window.speak(language)
                    self.told(window, name, **values)
                    self.assertEqual([text for text, w in self.words(window.root) if w.winfo_class() == "TButton" and text not in ("English", "العربية")], [window.t("windows.close")])
                    self.press(window, "windows.close")
        desktop.unseen(look)

    def test_the_repair(self):
        """What the Start menu opens if KazProof cannot start."""
        def look():
            import tkinter as tk
            from kazproof.interfaces.window import setup_window
            self.put()
            pack = setup.Package(VERSION, PACKAGE, b"the package", (server.WEB / "kazproof.ico").read_bytes(), b"the whole file")
            for language in ("en", "ar"):
                (self.at.env / "Scripts/pythonw.exe").unlink()
                window = setup_window.Window(tk.Tk(), self.stand.computer, pack, repairing=True, threaded=False)
                window.speak(language)
                self.told(window, "windows.repair.title")
                self.told(window, "windows.repair.about")
                self.press(window, "windows.go.repair")
                self.told(window, "windows.done.title")
                self.press(window, "windows.close")
                self.assertTrue(self.at.windowed.is_file())
                self.assertEqual(setup.listing(self.stand.computer).parts, setup.PARTS)
        desktop.unseen(look)

    def test_the_keyboard_stays_at_the_box(self):
        """Somebody who ticks a box with the space bar and presses it again must not begin the installation."""
        def look():
            window = self.shown()
            for name, variable in (("windows.wish.desktop", window.desktop), ("windows.wish.command", window.command)):
                before = variable.get()
                window.boxes[name].invoke()
                window.root.update()
                self.assertEqual((variable.get(), str(window.root.tk.call("focus", "-lastfor", window.root))), (not before, str(window.boxes[name])))
            self.press(window, "windows.cancel")
            self.assertEqual(self.stand.ran, [])
        desktop.unseen(look)

    def test_no_line_in_arabic_falls_apart(self):
        """Tk draws a line in pieces of 200 bytes. The end of a longer one stood before its beginning."""
        def look():
            window = self.shown()
            window.speak("ar")
            texts = setup.texts("ar")
            for scale in (1.0, 2.0):  # Twice as wide with the same letters is more than any screen has.
                window.scale = scale
                for name, text in texts.items():
                    lines = str(window.label(window.body, text).cget("text")).split("\n")
                    self.assertLessEqual(max(len(x.encode("utf-8")) for x in lines), 200, name)
                    self.assertEqual(" ".join(x.strip("\u202b\u202c") for x in lines), " ".join(text.split()))
            self.assertGreater(max(len(x.encode("utf-8")) for x in texts.values()), 200)
            self.press(window, "windows.cancel")
        desktop.unseen(look)

    def test_a_low_screen(self):
        """What does not fit can be reached, and the buttons stay in sight."""
        def look():
            from kazproof.interfaces.window import setup_window
            with patch.object(setup_window.Window, "most", lambda self: 420):
                for language in ("en", "ar"):
                    window = self.shown()
                    window.speak(language)
                    root = window.root
                    root.update()
                    last = [w for text, w in self.words(root) if w.winfo_class() == "Label"][-1]
                    button, = [w for text, w in self.words(root) if text == window.t("windows.go.install")]
                    self.assertEqual(root.winfo_height(), 420)
                    self.assertLessEqual(button.winfo_rooty() + button.winfo_height(), root.winfo_rooty() + 420)
                    self.assertGreater(last.winfo_rooty(), button.winfo_rooty())
                    root.focus_force()
                    root.update()
                    for _ in range(3):
                        button.event_generate("<Next>")
                    root.update()
                    self.assertLess(last.winfo_rooty() + last.winfo_height(), button.winfo_rooty())
                    self.told(window, "windows.plan.offline")
                    window.boxes["windows.wish.desktop"].invoke()
                    window.go(window.installed)  # A short page needs no bar.
                    self.assertFalse([w for w in window.body.master.winfo_children() if w.winfo_class() == "TScrollbar"])
                    self.press(window, "windows.close")
        desktop.unseen(look)

    def test_a_virus_scanner_took_the_command(self):
        """KazProof works without it, so the setup says how to go on."""
        real = self.stand.run

        def run(words, **given):
            done = real(words, **given)
            (self.at.env / "Scripts/kazproof.exe").unlink(missing_ok=True)
            return done
        self.stand.computer.run = run

        def look():
            window = self.shown()
            self.press(window, "windows.go.install")
            self.told(window, "windows.nocommand")
            self.press(window, "windows.go.again")
            window.boxes["windows.wish.command"].invoke()
            self.press(window, "windows.go.install")
            self.told(window, "windows.done.title")
            self.press(window, "windows.close")
        desktop.unseen(look)

    def test_a_removal_that_did_not_end_offers_the_next_try(self):
        def look():
            import tkinter as tk
            from kazproof.interfaces.window import setup_window
            self.put()
            pack = setup.Package(VERSION, PACKAGE, b"the package", (server.WEB / "kazproof.ico").read_bytes(), b"the whole file")
            real = setup.away
            window = setup_window.Window(tk.Tk(), self.stand.computer, pack, removing=True, threaded=False)
            with patch.object(setup, "away", lambda path: real(path) if path != self.at.gone or not path.exists() else (_ for _ in ()).throw(PermissionError(13, "in use"))):
                self.press(window, "windows.go.delete")
            self.told(window, "windows.left.used")
            desktop.put(self.at.root / "letter.txt", b"mine")
            self.press(window, "windows.go.again")
            self.press(window, "windows.go.delete")
            self.told(window, "windows.left")
            self.assertNotIn(window.t("windows.go.again"), [text for text, _ in self.words(window.root)])
            self.assertEqual([p.name for p in self.at.root.iterdir()], ["letter.txt"])
            self.press(window, "windows.close")
        desktop.unseen(look)

    def test_another_kazproof_that_answers(self):
        """The last page tells what was found and not what was hoped."""
        def look():
            import tkinter as tk
            from kazproof.interfaces.window import setup_window
            pack = setup.Package(VERSION, PACKAGE, b"the package", (server.WEB / "kazproof.ico").read_bytes(), b"the whole file")
            older = self.base / "Python/Scripts/kazproof.exe"
            desktop.put(older, b"")
            for held, before, after in ((self.stand.registry.held, "windows.plan.other", "windows.done.command"), (self.stand.registry.everyone, "windows.plan.otherstays", "windows.done.other")):
                held["Environment" if held is self.stand.registry.held else setup.EVERYBODY, "Path"] = (str(older.parent), 1)
                window = setup_window.Window(tk.Tk(), self.stand.computer, pack, threaded=False)
                self.told(window, before)
                self.press(window, "windows.go.install" if after == "windows.done.command" else "windows.go.repair")
                self.told(window, after)
                self.press(window, "windows.close")
        desktop.unseen(look)

    def test_work_beside_the_window(self):
        """The window answers while the setup works, and cannot be closed in the middle of a step."""
        def look():
            import tkinter as tk
            from kazproof.interfaces.window import setup_window
            pack = setup.Package(VERSION, PACKAGE, b"the package", (server.WEB / "kazproof.ico").read_bytes(), b"the whole file")
            go, real = threading.Event(), self.stand.run
            self.stand.computer.run = lambda words, **given: go.wait(20) and real(words, **given)
            root = tk.Tk()
            window = setup_window.Window(root, self.stand.computer, pack)
            self.press(window, "windows.go.install")
            until(lambda: root.update() or window.marks["env"][0].cget("text") == "…")
            window.close()
            window.speak("ar" if window.language == "en" else "en")
            self.assertTrue(root.winfo_exists())
            go.set()
            until(lambda: root.update() or not window.busy)
            self.told(window, "windows.done.title")
            window.close()
        desktop.unseen(look)


# For real --------------------------------------------------------------------------------------------

def made(package: bytes = b"") -> bytes:
    return setup_file.build(PACKAGE, package or desktop.wheel(), 1_700_000_000, "0" * 40)


@unittest.skipUnless(WINDOWS, "the setup is for Windows")
class WholeTests(Folder):
    """A real environment, a real package and real links, below the folder of the test. Only the registry is a stand-in."""

    def test_from_the_file_to_the_removal(self):
        path = self.base / "KazProof Setup.cmd"
        path.write_bytes(made())
        stand = Stand(self.base / "Müller & Söhne", real=True)
        here, at = stand.computer, setup.Layout(stand.computer)
        (here.settings / "window.json").write_bytes(SETTINGS)
        before = stand.everything()
        pack = setup.Package.read(path)
        self.assertEqual((pack.version, pack.whole), (VERSION, path.read_bytes()))
        setup.install(here, pack, setup.Wish(True, True))
        target, words = computer.read_link(at.links["menu"])
        self.assertEqual(at.links["menu"].read_bytes()[0x3C], 7)  # The form of a link holds there how the window appears: small, and not in front.
        self.assertEqual((target.lower(), words), (setup.black().lower(), f'/d /c ""{at.keep}" --start {" ".join(program.STARTED)}"'))
        self.assertEqual(computer.run([at.command, "--version"]), (0, f"kazproof {VERSION}\n"))
        listed = computer.run([at.python, "-m", "pip", "list", "--format=freeze"])[1]
        self.assertIn(f"kazproof=={VERSION}", listed)
        home_ = self.base / "own"
        env = desktop.surroundings(KAZPROOF_HOME=str(home_))
        with self.subTest("what the Start menu starts"):
            self.assertEqual(computer.run([at.python, *program.STARTED[:2], "-X", "utf8", "-c", "import kazproof, tkinter; print(kazproof.__file__)"])[1].strip(), str(at.env / "Lib/site-packages/kazproof/__init__.py"))
            if program.browser(computer.here()):
                self.window(at.windowed, program.STARTED, env, home_, at)
                self.clicked(at, env, home_)
        with self.subTest("the Start menu after the Python was removed"):
            self.gone(at, desktop.surroundings(LOCALAPPDATA=str(self.base / "Müller & Söhne"), APPDATA=str(self.base / "roaming"), USERPROFILE=str(self.base)))
        told = subprocess.run([at.command, "setup", "show", "--json"], capture_output=True, env=desktop.surroundings(LOCALAPPDATA=str(self.base / "Müller & Söhne")))
        shown = understood(told.stdout, f"setup show, which ended with {told.returncode}: {told.stderr[-2000:]!r}")
        self.assertEqual((shown["result"]["installed"], shown["result"]["folder"]), ("setup", str(at.root)))
        setup.install(here, pack, setup.Wish(False, False))
        self.assertFalse(at.links["desktop"].exists() or at.bin.exists())
        self.assertEqual(setup.remove(here), [])
        after = {k: v for k, v in stand.everything().items() if k.split("/")[0] != "Microsoft"}  # Windows itself keeps something there when a link is opened.
        self.assertIsNone(after.pop("Programs"))
        self.assertEqual(after, before)

    def click(self, link, env):
        """As in the Start menu, with everything that Windows does to a link."""
        return Unseen([Path(sys.base_prefix) / "pythonw.exe", "-I", "-c", "import os, sys; os.startfile(sys.argv[1])", link], env)

    def clicked(self, at, env, own):
        """From the link to the window of KazProof, and no black window stays."""
        script = self.click(at.links["menu"], env)
        numbers = []
        try:
            until(lambda: [w for w in script.windows() if w[0] in program.noted(own).get("browsers", []) and "KazProof" in w[1]], 60)
            numbers = program.noted(own)["browsers"]
            self.assertEqual([w for w in script.windows() if w[0] not in numbers], [])
            self.assertFalse([w for w in script.windows() if ctypes.windll.user32.IsIconic(ctypes.c_void_p(w[2]))])  # The black window was small, and this one is not.
            facts = program.noted(own)
            StartTests.leave(self, server.knock(facts["port"], facts["secret"]))
            until(lambda: not (own / program.NOTE).exists())
        finally:
            for one in numbers:
                desktop.stop(one)
        self.assertTrue(until(lambda: shutil.rmtree(own, ignore_errors=True) or not own.exists(), 20))

    def gone(self, at, env):
        """The setup opens and offers the repair. Before, Windows said that the Python venv launcher is sorry."""
        config = at.env / "pyvenv.cfg"
        held = config.read_text(encoding="utf-8")
        config.write_text(held.replace(sys.base_prefix, str(self.base / "gone")), encoding="utf-8")
        script = self.click(at.links["menu"], env)
        number = None
        try:
            number, title, window = until(lambda: [w for w in script.windows() if w[1].strip("\u202b\u202c") in (setup.say("en", "windows.setup"), setup.say("ar", "windows.setup")) and w[0] != script.made.number], 60)[0]
            until(lambda: [w[0] for w in script.windows()] == [number])
            self.assertFalse(ctypes.windll.user32.IsIconic(ctypes.c_void_p(window)))
            script.close(window)
            until(lambda: not script.windows())
            number = None
        finally:
            if number:
                desktop.stop(number)
            config.write_text(held, encoding="utf-8")

    def test_a_double_click(self):
        """The whole way from the script to the window, with the Python of this computer. The test closes it without a click on Install."""
        path = self.base / "KazProof-Setup.cmd"
        env = desktop.surroundings(LOCALAPPDATA=str(self.base / "local"), APPDATA=str(self.base / "roaming"), USERPROFILE=str(self.base))
        for data, words, title in ((made(), [], "KazProof Setup"), (made(), ["--remove"], "KazProof Setup"), (made().replace(b"kazproof/domain/wire.py", b"kazproof/domain/wirf.py"), [], "KazProof")):
            with self.subTest(title, words=words):
                path.write_bytes(data)
                script = Unseen(["cmd", "/d", "/c", str(path), *words], env)
                try:
                    number, _, window = until(lambda: [w for w in script.windows() if w[1].strip("\u202a\u202b\u202c") in (title, setup.say("ar", "windows.setup") if title != "KazProof" else title)], 60)[0]
                    self.assertEqual(script.ended(10), 0)  # The black window is gone, and the setup goes on.
                    script.close(window)
                    until(lambda: not any(w[0] == number for w in script.windows()))
                finally:
                    script.stop()
        self.assertEqual(sorted(p.name for p in self.base.iterdir()), ["KazProof-Setup.cmd"])

    def test_a_second_click(self):
        """Two windows of the setup would take each other's files away. The second one brings the first one forward and ends."""
        path = self.base / "KazProof-Setup.cmd"
        path.write_bytes(made())
        env = desktop.surroundings(LOCALAPPDATA=str(self.base / "local"), APPDATA=str(self.base / "roaming"), USERPROFILE=str(self.base))
        words = [Path(sys.base_prefix) / "pythonw.exe", "-I", path]
        first, second = Unseen(words, env), Unseen(words, env)
        third = None

        def there():
            return [w for w in first.windows() if w[1].strip("\u202b\u202c") in (setup.say("en", "windows.setup"), setup.say("ar", "windows.setup"))]
        try:
            until(lambda: 0 in (first.ended(), second.ended()), 60)
            (number, _, window), = there()
            self.assertEqual({first.ended(), second.ended()}, {0, None})
            other = Unseen(words, {**env, "LOCALAPPDATA": str(self.base / "another account")})  # That one is not in the way of anybody.
            third = other
            until(lambda: len(there()) == 2, 60)
            self.assertIsNone(other.ended())
            other.stop()
            first.close(window)
            until(lambda: None not in (first.ended(), second.ended()))
            third = Unseen(words, env)
            until(lambda: [w for w in there() if w[0] != number], 60)  # The first one is gone, so this one opens.
        finally:
            for one in filter(None, (first, second, third)):
                one.stop()

    def window(self, target, arguments, env, own, at):
        """The real browser, twice, on a desktop that nobody sees. It is closed as with the mouse. That the program then ends by itself is tested without a browser, because it takes a while."""
        first = Unseen([target, *arguments], env)
        numbers = []
        try:
            def open_():
                return [w for w in first.windows() if w[0] in program.noted(own).get("browsers", []) and "KazProof" in w[1]]
            number, title, window = until(open_, 60)[0]
            numbers.append(number)
            here = computer.Computer(at.root, self.base, self.base, own, Path(sys.base_prefix) / "python.exe", Registry())
            for act in (lambda: setup.install(here, setup.Package(VERSION, PACKAGE, b"", b"", b"")), lambda: setup.remove(here, True)):
                with self.assertRaises(setup.Refused) as caught:
                    act()
                self.assertEqual(caught.exception.name, "windows.open")
            self.assertTrue(at.windowed.is_file())
            second = Unseen([target, *arguments], env)
            self.assertEqual(second.ended(60), 0)
            numbers = program.noted(own)["browsers"]
            self.assertEqual((len(open_()), numbers), (1, [number]))
            files = [p for p in own.iterdir() if p.is_file() and p.name != program.LOCK]
            self.assertEqual([p.name for p in files], [program.NOTE])
            first.close(window)
            until(lambda: not open_())
            numbers = []
        finally:
            for one in numbers:
                desktop.stop(one)
            first.stop()
        self.assertTrue(until(lambda: shutil.rmtree(own, ignore_errors=True) or not own.exists(), 20))


@unittest.skipUnless(WINDOWS, "the script is for Windows")
class StarterTests(Folder):
    """The kept setup file as the Start menu opens it, with a real environment and a stand-in for the setup in it, below folders with signs that a script could change."""

    KEPT = setup_file.script(VERSION).replace(b"title KazProof Setup\r\n", b'>"%~dp0new.txt" echo %*\r\nren "%~dp0new.txt" said.txt\r\nexit /b\r\n')

    def test_the_program_or_the_repair(self):
        real = self.base / "real"
        subprocess.run([Path(sys.base_prefix) / "python.exe", "-m", "venv", "--without-pip", real], check=True, creationflags=0x08000000)
        (real / "Lib/site-packages/kazproof.pth").write_text(f"{ROOT / 'src'}\n", encoding="utf-8")
        (real / "Lib/site-packages/probe.py").write_text("import pathlib, sys\npathlib.Path(sys.prefix, 'new').write_text(ascii([sys.executable, sys.argv[1:]]))\npathlib.Path(sys.prefix, 'new').replace(pathlib.Path(sys.prefix, 'began'))\n", encoding="utf-8")
        good = (real / "pyvenv.cfg").read_text(encoding="utf-8")

        def start(root, wait):
            for name in ("env/began", "said.txt"):
                (root / name).unlink(missing_ok=True)
            done = subprocess.run(f'"{setup.black()}" /d /c ""{root / "setup.cmd"}" --start -E -P -m probe one"', capture_output=True, stdin=subprocess.DEVNULL, env=desktop.surroundings(), creationflags=0x08000000, timeout=60)
            self.assertEqual((done.stdout, done.stderr), (b"", b""))
            until((root / wait).exists)
            self.assertFalse((root / ("said.txt" if wait == "env/began" else "env/began")).exists())
            return done.returncode
        for name in ("plain", "أحمد علي", "A & B", "100% Kim", "a^b", "Hey! (x86)", "O'Brien", "a=b;c,d", "@home"):
            with self.subTest(name):
                root = self.base / name
                root.mkdir()
                real.rename(root / "env")
                try:
                    (root / "setup.cmd").write_bytes(self.KEPT)
                    self.assertEqual(start(root, "env/began"), 0)
                    self.assertEqual(eval((root / "env/began").read_text())[1], ["one"])
                    (root / "env/pyvenv.cfg").write_text(good.replace(sys.base_prefix, str(self.base / "gone")), encoding="utf-8")
                    self.assertEqual(start(root, "said.txt"), 1)
                    self.assertEqual((root / "said.txt").read_text().strip(), "--repair")
                    (root / "env/pyvenv.cfg").write_text(good, encoding="utf-8")
                    path = root / "env/Lib/site-packages/kazproof.pth"
                    held = path.read_bytes()
                    path.write_bytes(b"")  # A part of the program is missing.
                    self.assertEqual(start(root, "said.txt"), 1)
                    path.write_bytes(held)
                    windowed = root / "env/Scripts/pythonw.exe"  # A virus scanner can take away this one alone.
                    windowed.rename(windowed.with_suffix(".away"))
                    self.assertEqual(start(root, "said.txt"), 1)
                    windowed.with_suffix(".away").rename(windowed)
                finally:
                    until(lambda: self.moved(root / "env", real))

    @staticmethod
    def moved(old, new):
        try:
            old.rename(new)
        except OSError:
            return False
        return True

    def test_no_environment_at_all(self):
        (self.base / "setup.cmd").write_bytes(self.KEPT)
        done = subprocess.run(f'"{setup.black()}" /d /c ""{self.base / "setup.cmd"}" --start x"', capture_output=True, stdin=subprocess.DEVNULL, creationflags=0x08000000, timeout=60)
        self.assertEqual((done.returncode, done.stdout, done.stderr), (1, b"", b""))
        until(lambda: (self.base / "said.txt").exists() and (self.base / "said.txt").read_text().strip() == "--repair")


@unittest.skipUnless(WINDOWS, "links are for Windows")
class LinkTests(Folder):
    def test_a_link_and_what_is_none(self):
        path, target = self.base / "قائمة" / "KazProof.lnk", self.base / "Größe & Co" / "pythonw.exe"
        desktop.put(target, b"")
        computer.write_link(path, target, "-E -m x", target, "about")
        self.assertEqual(computer.read_link(path), (str(target), "-E -m x"))
        found = []
        threads = [threading.Thread(target=lambda: found.append(computer.read_link(path))) for _ in range(8)]
        for one in threads:
            one.start()
        for one in threads:
            one.join()
        self.assertEqual(found, [(str(target), "-E -m x")] * 8)
        for data in (b"", b"no link", path.read_bytes()[:40]):
            path.write_bytes(data)
            self.assertEqual(computer.read_link(path), ("", ""))
        self.assertEqual(computer.read_link(self.base / "none.lnk"), ("", ""))
        self.assertRaises(OSError, computer.write_link, self.base / "Größe & Co/pythonw.exe/x.lnk", target, "", target, "")


# The setup file ----------------------------------------------------------------------------------------

class FileTests(Folder):
    @classmethod
    def setUpClass(cls):
        cls.package = desktop.wheel()
        cls.data = made(cls.package)

    def test_the_same_bytes_each_time(self):
        self.assertEqual(hashlib.sha256(self.data).digest(), hashlib.sha256(made(self.package)).digest())
        self.assertNotEqual(self.data, setup_file.build(PACKAGE, self.package, 1_700_000_000, "1" * 40))

    def test_the_icon_is_the_mark(self):
        with patch.object(zlib, "compress", side_effect=AssertionError("every version of zlib packs in its own way")), patch.object(zlib, "compressobj", side_effect=AssertionError("the same")):
            made = icon.icon()
        self.assertTrue((server.WEB / "kazproof.ico").read_bytes() == made, "run python tools/icon.py")
        self.assertEqual({size: len(pixels) for size, pixels in icon.held(made).items()}, {size: size * size * 4 for size in icon.SIZES})

    def test_the_stream_of_a_picture(self):
        """Everybody else can read what the tool packed: repeated pieces of every length, near and as far back as one may lie, and bytes that never repeat."""
        some = random.Random(1).randbytes(33_000)
        for data in (b"", b"a", some, bytes(range(256)) * 200, *(some[:n] + b"-" + some[:n] + b"+" for n in range(1, 300)), *(some[:n] + some[:300] for n in (32_766, 32_767, 32_768, 32_769)), *(b"ab" * n for n in (1, 2, 3, 129, 130, 5000))):
            self.assertTrue(zlib.decompress(icon.packed(data)) == data, len(data))

    def test_what_it_holds(self):
        with zipfile.ZipFile(io.BytesIO(self.data)) as held:
            self.assertIsNone(held.testzip())
            names = held.namelist()
            self.assertEqual(set(names), {"__main__.py", "package/about.json", "package/KazProof.ico", f"package/{PACKAGE}", *setup_file.NEEDED})
            self.assertEqual(held.read(f"package/{PACKAGE}"), self.package)
            for name in setup_file.NEEDED:
                self.assertEqual(held.read(name), (ROOT / "src" / name).read_bytes())
            compile(held.read("__main__.py"), "__main__.py", "exec")
            held.read("__main__.py").decode("ascii")  # An old Python reads it, too.

    def test_the_check_of_a_release(self):
        """`tools/release.py` looks into the setup file, and sees what does not belong there."""
        name = setup_file.name(VERSION)
        about = {"version": VERSION, "commit": "0" * 40, "files": {name: {}}}
        (self.base / PACKAGE).write_bytes(self.package)
        place = self.base / name
        place.write_bytes(self.data)
        self.assertIn("the package of this release", release.setup(self.base, about))
        self.assertIn("none", release.setup(self.base, {**about, "files": {}}))
        home_ = "C:" + "\\Users\\" + "somebody" + "\\notes.txt"
        script, rest = self.data.split(b"PK\x03\x04", 1)
        for wrong in (script.replace(b"6", b"7") + b"PK\x03\x04" + rest, setup_file.build(PACKAGE, self.package, 1_700_000_000, "1" * 40), setup_file.build(PACKAGE, desktop.wheel(b"other"), 1_700_000_000, "0" * 40)):
            place.write_bytes(wrong)
            self.assertRaises(release.Failure, release.setup, self.base, about)
        with patch.object(setup_file, "SCRIPT", setup_file.SCRIPT.replace("rem You can read this script.", f"rem {home_}")):
            place.write_bytes(made(self.package))
        self.assertTrue(any(name in x and "somebody" in x for x in self.disclosed(about)))

    def disclosed(self, about):
        try:
            release.private(self.base, about)
        except release.Failure as problem:
            return str(problem).splitlines()
        return []

    def test_the_setup_needs_no_other_module(self):
        """It runs without the rest of KazProof, so nothing else may be missing."""
        path = self.base / "setup.pyzw"
        path.write_bytes(self.data)
        code = f"import sys; sys.path.insert(0, {str(path)!r}); from kazproof.interfaces.window import setup, computer, program; print(setup.say('ar', 'windows.close'), len(setup.Package.read(__import__('pathlib').Path({str(path)!r})).data)); print([m for m in sys.modules if m.startswith('kazproof') and str(getattr(sys.modules[m], '__file__', '')).find('setup.pyzw') < 0])"
        done = subprocess.run([sys.executable, "-I", "-X", "utf8", "-c", code], capture_output=True, encoding="utf-8", cwd=self.base)
        self.assertEqual((done.stderr, done.stdout.splitlines()), ("", [f"إغلاق {len(self.package)}", "[]"]))

    def test_the_script_can_be_read(self):
        script = self.data.partition(b"PK\x03\x04")[0]
        self.assertEqual(script.count(b"\n"), script.count(b"\r\n"))
        text = script.decode("utf-8")
        self.assertEqual(text.count(setup_file.GET), 1)  # the command that is shown is the command that runs
        self.assertEqual(text.count("%GET%"), 4)
        self.assertEqual(len(re.findall(r'^set "GET=', text, re.M)), 1)
        self.assertNotRegex(text, r"(?i)https?://|bitsadmin|curl|invoke-webrequest|downloadstring|encodedcommand|runas|executionpolicy")
        labels = set(re.findall(r"^:(\w+)", text, re.M))
        self.assertEqual({x for x in re.findall(r"(?:goto|call) :?(\w+)", text) if x not in ("powershell",)} - labels, set())
        self.assertTrue(text.isprintable() or all(c.isprintable() or c in "\r\n" for c in text))
        for line in text.split("\r\n"):
            self.assertLess(len(line), 1000)


@unittest.skipUnless(WINDOWS, "the script is for Windows")
class ScriptTests(Folder):
    """The script with stand-ins for `reg`, `winget` and the question. The real Python is only reached through a link below the test."""

    def setUp(self):
        super().setUp()
        self.bin, self.local = self.base / "stand-ins", self.base / "local"
        self.asked, self.got, self.began = self.base / "asked.txt", self.base / "got.txt", self.base / "began.txt"
        self.python = self.local / "Programs/Python/Python315"
        self.python.parent.mkdir(parents=True)
        self.tool("reg", "exit /b 1")

    def tool(self, name, *lines):
        desktop.put(self.bin / f"{name}.cmd", "\r\n".join(["@echo off", *lines, ""]).encode())

    def answer(self, number):
        self.tool("powershell", f'>>"{self.asked}" set EN', f"exit /b {number}")

    def winget(self, *lines):
        self.tool("winget", f'>>"{self.got}" echo %*', *lines)

    def link(self):
        return f'mklink /J "{self.python}" "{sys.base_prefix}" >nul'

    def beginning(self):
        """Writes down how it was started, instead of the window."""
        return f"import sys, pathlib; new = pathlib.Path({ascii(str(self.began))} + '.new'); new.write_text(ascii([sys.argv, sys.executable, sys.flags.isolated]), encoding='utf-8'); new.replace({ascii(str(self.began))})"

    def run_(self, line, folder=None):
        env = {**desktop.surroundings(), "PATH": f"{self.bin};{os.environ['SYSTEMROOT']}\\System32", "LOCALAPPDATA": str(self.local), "ProgramFiles": str(self.base / "none"), "PATHEXT": ".COM;.EXE;.BAT;.CMD"}
        env = {k: v for k, v in env.items() if k.lower() != "nodefaultcurrentdirectoryinexepath"}  # A double click has no such protection.
        return subprocess.run(line, capture_output=True, env=env, cwd=folder, stdin=subprocess.DEVNULL, creationflags=0x08000000, timeout=120)

    def start(self, *words, name="KazProof-Setup.cmd"):
        path = self.base / name
        path.parent.mkdir(parents=True, exist_ok=True)
        with patch.object(setup_file, "BEGIN", self.beginning()):
            path.write_bytes(setup_file.build(PACKAGE, desktop.wheel(), 1_700_000_000, "0" * 40))
        done = self.run_(f'cmd /d /c ""{path}" {" ".join(words)}"', path.parent)
        return path, done.returncode, done.stdout.decode("utf-8", "replace"), done.stderr.decode("utf-8", "replace")

    def test_a_python_that_is_there(self):
        subprocess.run(["cmd", "/c", "mklink", "/J", str(self.python), sys.base_prefix], check=True, capture_output=True)
        self.answer(6)
        self.winget()
        for name in ("KazProof-Setup.cmd", "My Files (1) & more/Müller 100% !x!/KazProof Setup (2).cmd"):
            with self.subTest(name):
                self.began.unlink(missing_ok=True)
                path, code, out, err = self.start("--remove", name=name)
                self.assertEqual((code, err), (0, ""))
                argv, program_, isolated = eval(until(lambda: self.began.exists() and self.began.read_text(encoding="utf-8")))
                self.assertEqual([os.path.normcase(argv[0]), *argv[1:]], [os.path.normcase(str(path)), "--remove"])
                self.assertEqual((Path(program_).name.lower(), isolated), ("pythonw.exe", 1))
                self.assertIn("closes by itself", out)
        self.assertFalse(self.asked.exists() or self.got.exists())  # Nobody was asked and nothing was fetched.

    def test_programs_beside_the_file(self):
        """Any page can put a file into the folder with the downloads. The script starts nothing that lies there."""
        down, planted = self.base / "Downloads", self.base / "planted.txt"
        for name in ("chcp", "cmd", "find", "powershell", "py", "python", "pythonw", "pyw", "reg", "where", "winget"):
            desktop.put(down / f"{name}.cmd", f'@echo off\r\n>>"%~dp0..\\planted.txt" echo {name}\r\n'.encode())
        self.answer(6)
        self.winget(self.link())
        with self.subTest("the stand-ins would work"):
            env = {**{k: v for k, v in os.environ.items() if k.lower() != "nodefaultcurrentdirectoryinexepath"}, "PATHEXT": ".COM;.EXE;.BAT;.CMD"}
            subprocess.run(["cmd", "/d", "/c", "winget"], env=env, cwd=down, creationflags=0x08000000, timeout=60)
            self.assertEqual(planted.read_text().split(), ["winget"])
            planted.unlink()
        for round_ in ("without Python", "with Python"):
            with self.subTest(round_):
                self.began.unlink(missing_ok=True)
                _, code, _, err = self.start(name="Downloads/KazProof-Setup.cmd")
                self.assertFalse(planted.exists(), planted.exists() and planted.read_text())
                self.assertEqual((code, err), (0, ""))
                until(self.began.exists)
        self.assertEqual(self.got.read_text().strip(), setup_file.GET.removeprefix("winget "))  # Once, and it was the real one.

    def test_a_user_name_with_signs_of_the_script(self):
        """Python lies below the folder of the person, and nothing else tells where it is."""
        import _winapi
        self.answer(7)
        for name in ("أحمد علي", "A & B", "100% Kim", "a^b", "Hey! (x86)", "O'Brien"):
            with self.subTest(name):
                self.began.unlink(missing_ok=True)
                self.local = self.base / name / "AppData/Local"
                self.python = self.local / "Programs/Python/Python315"
                self.python.parent.mkdir(parents=True)
                _winapi.CreateJunction(sys.base_prefix, str(self.python))
                self.addCleanup(self.python.rmdir)
                path, code, _, err = self.start(name=f"{name}/Downloads/KazProof-Setup (1).cmd")
                self.assertEqual((code, err), (0, ""))
                argv, program_, _ = eval(until(lambda: self.began.exists() and self.began.read_text(encoding="utf-8")))
                self.assertEqual((os.path.normcase(argv[0]), os.path.normcase(program_)), (os.path.normcase(str(path)), os.path.normcase(str(self.python / "pythonw.exe"))))
        self.assertFalse(self.asked.exists())

    def test_the_question_fits_a_python_that_cannot_be_used(self):
        """Somebody with an older Python, or one from the Store, must not read that there is none."""
        said = self.said()
        for language, words in (("EN", ("An older Python, or one from the Microsoft Store, cannot be used", "Leave it open")), ("AR", ("إصدار أقدم", "Microsoft Store", "اتركها مفتوحة"))):
            for word in words:
                self.assertIn(word, said[language])

    @staticmethod
    def said():
        """The first question, as the box gets it."""
        held = {}
        for name, text in re.findall(r'^set "(WHY|WHY_AR|EN|AR)=(.*)"$', setup_file.script(VERSION).decode("utf-8").replace("\r", ""), re.M):
            held.setdefault(name, re.sub(r"%(\w+)%", lambda m: {**held, "GET": setup_file.GET}[m[1]], text) if len(held) < 4 else "")
        return held

    def test_a_removal_after_python_was_removed(self):
        """Windows starts what the setup wrote into its list. The Python of that time is gone, and the file looks for another one, or says for what it needs one."""
        stand = Stand(self.base / "100% A & B")
        with patch.object(setup_file, "BEGIN", self.beginning()):
            whole = setup_file.build(PACKAGE, desktop.wheel(), 1_700_000_000, "0" * 40)
        setup.install(stand.computer, setup.Package(VERSION, PACKAGE, b"the package", b"the icon", whole))
        self.assertFalse(stand.computer.python.exists())
        line = stand.registry.read(setup.KEY, "UninstallString")[0]
        self.answer(7)
        self.winget()
        self.assertEqual(self.run_(line).returncode, 1)
        self.assertIn("The removal of KazProof needs Python", self.asked.read_text())
        self.assertFalse(self.began.exists())
        subprocess.run(["cmd", "/c", "mklink", "/J", str(self.python), sys.base_prefix], check=True, capture_output=True)
        self.assertEqual(self.run_(line).returncode, 0)
        argv = eval(until(lambda: self.began.exists() and self.began.read_text(encoding="utf-8")))[0]
        self.assertEqual((os.path.normcase(argv[0]), argv[1:]), (os.path.normcase(str(setup.Layout(stand.computer).keep)), ["--remove"]))

    def test_a_start_after_python_was_removed(self):
        """The Start menu opens the kept file with this word. The question says why KazProof does not start."""
        self.answer(7)
        self.winget()
        self.assertEqual(self.start("--repair")[1], 1)
        self.assertIn("KazProof cannot start. It needs Python", self.asked.read_text())
        self.assertFalse(self.began.exists() or self.got.exists())
        self.answer(6)
        self.winget(self.link())
        self.assertEqual(self.start("--repair")[1], 0)
        self.assertEqual(eval(until(lambda: self.began.exists() and self.began.read_text(encoding="utf-8")))[0][1:], ["--repair"])

    def test_another_account(self):
        """Python would land in the account of the administrator. So this is told before anything is offered, also if a person asks for the removal or the repair."""
        self.tool("powershell", "if defined CODE if not defined EN (echo Rana الأولى/A ^& B 100%%& exit /b 0)", f'>>"{self.asked}" set EN', "exit /b 6")
        self.winget(self.link())
        for words in ((), ("--remove",), ("--repair",)):
            with self.subTest(words):
                self.asked.unlink(missing_ok=True)
                _, code, out, err = self.start(*words)
                self.assertEqual((code, err), (1, ""))
                self.assertIn("Nothing was downloaded", out)
                told = self.asked.read_text(encoding="utf-8")
                self.assertIn("You are signed in as Rana الأولى, but the setup runs as A & B 100%.", told)
                self.assertNotIn("Python", told)
                self.assertFalse(self.got.exists() or self.began.exists())

    def test_who_is_signed_in(self):
        """The real PowerShell and the real question to Windows. Only the name of the account that the script runs in is another one."""
        line = next(x for x in setup_file.SCRIPT.splitlines() if x.startswith("for /f") and "Session" in x)
        line = line.partition(' -Command "')[2].partition('" 2^>nul')[0]
        env = desktop.surroundings(CODE=re.search(r'^set "CODE=(.*)"$', setup_file.SCRIPT, re.M)[1])
        runs, signed = computer.accounts()
        for name, told in ((None, ""), ("'Somebody Else'", f"{signed}/Somebody Else" if signed else ""), ("''", "")):
            code = line if name is None else line.replace("[Environment]::UserName", name)
            done = subprocess.run(["powershell", "-NoProfile", "-Command", "[Console]::OutputEncoding = [Text.Encoding]::UTF8; " + code], capture_output=True, env=env, creationflags=0x08000000)
            self.assertEqual((done.returncode, done.stderr, done.stdout.decode("utf-8").strip()), (0, b"", told if name or runs.casefold() == signed.casefold() else f"{signed}/{runs}"), name)

    def test_no_python_and_yes(self):
        self.answer(6)
        self.winget(self.link())
        path, code, out, err = self.start()
        self.assertEqual((code, err), (0, ""))
        until(self.began.exists)
        self.assertEqual(self.got.read_text().strip(), setup_file.GET.removeprefix("winget "))
        self.assertIn(setup_file.GET, self.asked.read_text())  # The command was shown before,
        self.assertIn("internet", self.asked.read_text())
        self.assertIn(setup_file.GET, out)  # and once more while it runs.

    def test_no_python_and_no(self):
        self.answer(7)
        self.winget(self.link())
        _, code, out, err = self.start()
        self.assertEqual((code, err), (1, ""))
        self.assertIn("Nothing was installed", out)
        self.assertFalse(self.got.exists() or self.began.exists())

    def test_a_question_that_cannot_be_asked_is_no_yes(self):
        self.answer(1)
        self.winget(self.link())
        self.assertEqual(self.start()[1], 1)
        self.assertFalse(self.got.exists() or self.began.exists())

    def test_python_did_not_come(self):
        self.answer(6)
        self.winget("exit /b 5")
        self.assertEqual(self.start()[1], 1)
        self.assertIn("could not be installed", self.asked.read_text())
        self.assertFalse(self.began.exists())

    def test_without_winget(self):
        self.answer(1)
        self.assertEqual(self.start()[1], 1)
        self.assertIn("choose a file with the name Windows installer", self.asked.read_text())
        self.assertFalse(self.began.exists())

    def test_a_python_that_does_not_fit(self):
        """One without windows, or an old one, answers the question of the script with no."""
        test = re.search(r'set "TEST=(.*)"', setup_file.SCRIPT)[1]
        self.assertEqual(subprocess.run([sys.executable, "-I", "-c", test]).returncode, 0)
        for before in ("import sys; sys.version_info = (3, 10)", "import sys; sys.modules['tkinter'] = None", "import sys; sys.base_prefix = 'C:/Program Files/WindowsApps/x'"):
            self.assertEqual(subprocess.run([sys.executable, "-I", "-c", f"{before}\n{test}"], capture_output=True).returncode, 1, before)

    def test_the_question_itself(self):
        """The real PowerShell with everything but the box, in both languages."""
        line = next(x for x in setup_file.SCRIPT.splitlines() if x.startswith("call powershell")).removeprefix("call powershell -NoProfile -Command ").strip('"').replace("%~1", "YesNo")
        said = self.said()
        env = desktop.surroundings(EN=said["EN"], AR=said["AR"])
        for language, words in (("en", "Download and install Python now?"), ("ar", "هل تريد تنزيل Python وتثبيته الآن؟")):
            code = "[Console]::OutputEncoding = [Text.Encoding]::UTF8; function Get-UICulture { [Globalization.CultureInfo]'%s' }; function Ask { $args -join '~' | Write-Host; 6 }; " % language
            code += line.replace("[System.Windows.Forms.MessageBox]::Show($text, 'KazProof Setup', 'YesNo', 'Information', 'Button1', $way)", "(Ask $text 'KazProof Setup' 'YesNo' 'Information' 'Button1' ([System.Windows.Forms.MessageBoxOptions]$way))")
            done = subprocess.run(["powershell", "-NoProfile", "-Command", code], capture_output=True, env=env, creationflags=0x08000000)
            told = done.stdout.decode("utf-8")
            self.assertEqual(done.returncode, 6, done.stderr)
            self.assertIn(words, told)
            self.assertIn(f"\n{setup_file.GET}", told.replace("\r", ""))
            self.assertNotIn("|", told)
            self.assertIn("RightAlign, RtlReading" if language == "ar" else "~0", told)


class ImportTests(unittest.TestCase):
    def test_every_system_can_import_everything(self):
        """Only what has to do with Windows itself is missing elsewhere."""
        code = f"import subprocess, sys; sys.path[:0] = [{str(ROOT / 'src')!r}, {str(ROOT / 'tools')!r}]; import kazproof.assist.redact, tempfile; sys.modules.update(winreg=None, msvcrt=None, ctypes=None, tkinter=None); import kazproof.interfaces.window.computer as c, kazproof.interfaces.window.program, kazproof.interfaces.window.setup, kazproof.interfaces.window.installed, kazproof.interfaces.window.setup_window, setup_file; print(c.Registry, 'http.client' in sys.modules)"
        done = subprocess.run([sys.executable, "-I", "-c", code], capture_output=True, text=True)
        self.assertEqual((done.stderr, done.stdout.strip()), ("", "<class 'kazproof.interfaces.window.computer.Registry'> False"))


if __name__ == "__main__":
    unittest.main()
