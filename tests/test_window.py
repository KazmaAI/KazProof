"""The frame of the window: who gets an answer, what a page may ask, work that takes long, and the page in a real browser."""
from __future__ import annotations

import json
from pathlib import Path
import re
import sys
import threading
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests")]

from kazproof.app.outcome import Outcome
from kazproof.domain.errors import InvalidInput
from kazproof.interfaces.window import home, server
from kazproof.interfaces.window.actions import Action, name, option
from kazproof.interfaces.window.jobs import Jobs
from kazproof.storage import store
from support.browser import CHROME, Browser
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
        self.assertNotEqual(self.window.key, server.Window(self.home, None).key)
        self.assertIn("/#key=", self.address())

    def test_no_other_file_is_served(self):
        for path in ("/../server.py", "/..%2fserver.py", "/%2e%2e/server.py", "//etc/passwd", "/pages/../../server.py", "/C:/Windows/win.ini", "/api/files/x", "/api/jobs/x", "/api/ask/projects.list", "/api/"):
            self.assertIn(self.send("GET", path)[0], (403, 404), path)

    def test_requests_that_do_not_fit(self):
        for path, body, said in (("/api/ask/nothing", b"{}", "no action"), ("/api/ask/projects.list", b"[]", "object"), ("/api/ask/projects.list", b"{", "no JSON"), ("/api/ask/projects.list", b'{"x": 1}', "x"),
                                 ("/api/ask/projects.open", b"{}", "path"), ("/api/ask/projects.open", b'{"path": 1}', "string"), ("/api/ask/projects.open", b'{"path": "a.toml"}', "whole path"), ("/api/ask/projects.forget", b'{"project": "0"}', "not in the list")):
            told = json.loads(self.send("POST", path, body)[2])
            self.assertEqual((told["ok"], told["code"]), (False, 2))
            self.assertIn(said, told["error"])
        self.assertEqual(self.send("POST", "/api/ask/projects.list", b"", Content_Length="99999999")[0], 413)
        self.assertEqual(self.send("POST", "/api/ask/projects.list", None, Content_Length=None)[0], 413)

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

    def test_only_a_project_gets_into_the_list(self):
        self.write("other.toml", "a = 1")
        self.assertEqual(self.ask("projects.open", ok=False, path=str(self.base / "other.toml"))["code"], 2)
        self.assertEqual(self.home.projects(), [])

    def test_damaged_settings(self):
        for text in ("{", "[]", '{"version": 2, "projects": []}', '{"version": 1, "projects": [1]}', "[" * 5000):
            self.write("home/window.json", text)
            found = home.Home(self.home.place)
            self.assertEqual((found.projects(), found.look, bool(found.problem)), ([], "system", True))
        self.write("home/window.json", '{"version": 1, "projects": [], "look": 5, "person": "Rana"}')
        self.assertEqual((home.Home(self.home.place).look, home.Home(self.home.place).person), ("system", "Rana"))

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

    def test_the_listener_is_gone_afterwards(self):
        jobs = Jobs()
        jobs.close()
        self.assertNotIn(jobs._step, store.LISTENERS)
        self.assertRaises(ValueError, jobs.start, "a", lambda: None)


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


@unittest.skipUnless(CHROME, "needs Chrome or Edge")
class PageTests(WindowCase):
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
