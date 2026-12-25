"""What KazProof needs: how each part is looked for, what may be started at all, how an installation ends, and the page. Stand-ins take the place of every program, so nothing is installed."""
from __future__ import annotations

import ast
import base64
from contextlib import chdir
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time
import tomllib
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests")]

from kazproof.assist import process
from kazproof.assist.process import Done
from kazproof.domain.errors import NotPermitted
from kazproof.interfaces.window import needs, server
from kazproof.interfaces.window.actions import needs as actions
from kazproof.report.fonts import Shelf
from support.browser import CHROME, Browser
from support.typeface import font
from support.window import WindowCase

# Answers as its plan says, and writes down how it was started. `beat` shows for how long it lived.
PROGRAM = """import base64, json, os, subprocess, sys, time
from pathlib import Path
own = Path(sys.argv[0])
note = own.with_name(f"{time.time_ns():020}-{os.getpid()}.written")  # Three of them start at once, and Windows mixes what they add to one file.
note.write_text(json.dumps([own.stem, sys.argv[1:], sorted(os.environ)]), encoding="utf-8")
note.rename(note.with_suffix(".asked"))  # Whole or not at all, because some of them are ended while they work.
plan = json.loads(own.with_suffix(".json").read_text(encoding="utf-8"))
told = plan.get(" ".join(sys.argv[1:])) or plan.get("*") or {"code": 1}
if "starts" in told:
    subprocess.Popen([sys.executable, "-I", "-c", told["starts"]], cwd=own.parent, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
out = base64.b64decode(told.get("out", "")) * told.get("times", 1)
sys.stdout.buffer.write(out)
sys.stdout.buffer.flush()
sys.stderr.buffer.write(base64.b64decode(told.get("err", "")))
until = time.monotonic() + told.get("seconds", 0)
while time.monotonic() < until:
    with open(own.with_name("beat.txt"), "a") as file:
        file.write(".")
    time.sleep(0.05)
for name in told.get("makes", ()):
    own.with_name(name + ".later").rename(own.with_name(name + ".py"))
sys.exit(told.get("code", 0))
"""
DOCKER = {"--version": "Docker version 29.1.2, build 57d3ebd\n", "context inspect --format {{.Endpoints.docker.Host}}": "npipe:////./pipe/docker_engine\n", "version --format {{.Server.Version}}": "29.1.2\n"}
SCANS = {"--version": "tesseract v5.5.6\r\n leptonica-1.87\r\n", "--list-langs": 'List of available languages in "C:\\Tesseract-OCR/tessdata/" (3):\r\nara\r\neng\r\nosd\r\n'}
GIT = {"--version": "git version 2.51.0.windows.1\n"}
BWRAP = {"--version": "bubblewrap 0.11.0\n"}


class StandIn(needs.Computer):
    """A computer out of small scripts in one folder. `ways` says how a program is found."""

    system = "win32"

    def __init__(self, folder: Path, **given):
        self.folder, self.ways, self.adopted, self.letters = folder, {}, [], True
        folder.mkdir(parents=True, exist_ok=True)
        for name, answers in given.items():
            self.put(name, answers)

    def put(self, name: str, answers, way: str = "path", later: bool = False) -> None:
        """`answers` are texts, bytes or whole plans, by the words of the question. `*` answers every other one."""
        def plan(x):
            told = x if isinstance(x, dict) else {"out": x}
            return {k: base64.b64encode(v.encode() if isinstance(v, str) else v).decode() if k in ("out", "err") else v for k, v in told.items()}
        (self.folder / f"{name}.json").write_text(json.dumps({k: plan(v) for k, v in answers.items()}), encoding="utf-8")
        (self.folder / f"{name}.{'later' if later else 'py'}").write_text(PROGRAM, encoding="utf-8")
        self.ways[name] = way

    def _look(self, name: str, way: str) -> Path | None:
        path = self.folder / f"{name}.py"
        return path if path.is_file() and self.ways[name] == way else None

    def named(self, name):
        return self._look(name, "path")

    def newer(self, name):
        return self._look(name, "newer")

    def usual(self, name):
        return self._look(name, "usual")

    def adopt(self, folder):
        self.adopted.append(folder)

    def command(self, place):
        return [sys.executable, "-I", "-B", str(place)]

    def shelf(self):
        return Shelf([], [self.folder] if self.letters else [])

    def quick(self, command, **given):
        """In the place of `Program`, with the same answers and without a process. For long tables."""
        told = json.loads(Path(command[3]).with_suffix(".json").read_text(encoding="utf-8")).get(" ".join(command[4:])) or {"code": 1}
        return Mock(run=lambda: Done(told.get("code", 0), base64.b64decode(told.get("out", "")), base64.b64decode(told.get("err", ""))))

    def asked(self) -> list[list]:
        """Every start of a program: name, words, names of the variables that it got."""
        return [json.loads(x.read_text(encoding="utf-8")) for x in sorted(self.folder.glob("*.asked"))]


class NeedsCase(WindowCase):
    def setUp(self):
        super().setUp()
        self.here = StandIn(self.base / "computer")
        (self.here.folder / "DejaVuSans.ttf").write_bytes(font())
        started = patch.object(needs, "Computer", lambda: self.here)
        started.start()
        self.addCleanup(started.stop)
        self.addCleanup(actions.LAST.clear)

    def whole(self) -> StandIn:
        for name, answers in (("git", GIT), ("tesseract", SCANS), ("docker", DOCKER), ("bwrap", BWRAP)):
            self.here.put(name, answers)
        return self.here

    def parts(self) -> dict:
        self.told = self.ask("needs.list")
        return {x["id"]: x for x in self.told["parts"]}

    def winget(self, **plan) -> None:
        self.here.put("winget", {"*": plan})

    def install(self, part: str = "git", *, code: int = 0) -> dict:
        """How it ended. Without the part it is a failure, also if `winget` says something else."""
        told = self.job("needs.install", state="failed" if code else "done", part=part, terms=True)
        self.assertEqual(told["code"], code, told)
        last = self.ask("needs.list")["ended"][part]
        if not code:
            self.assertEqual(told["outcome"]["result"], last)
        return last


class LookTests(NeedsCase):
    def test_everything_is_there(self):
        self.whole()
        for system, count in (("win32", 6), ("darwin", 6), ("linux", 7)):
            with self.subTest(system):
                self.here.system = system
                parts = self.parts()
                self.assertEqual((len(parts), {x["state"] for x in parts.values()}, self.told["missing"]), (count, {"ready"}, []))
                self.assertEqual({x["install"] for x in parts.values()} | {x["copy"] or None for x in parts.values()}, {None})
        self.assertEqual((parts["git"]["version"], parts["tesseract"]["version"], parts["docker"]["version"], parts["bwrap"]["version"]), ("2.51.0", "5.5.6", "29.1.2", "0.11.0"))
        self.assertEqual((parts["python"]["version"], parts["python"]["place"]), (".".join(map(str, sys.version_info[:3])), sys.executable))
        self.assertEqual([x["id"] for x in parts.values() if not x["optional"]], ["python", "browser"])
        self.assertEqual(sorted(parts["tesseract"]["languages"]), ["ara", "eng"])
        self.assertEqual(tomllib.loads(parts["tesseract"]["line"])["command"], [str(self.here.folder / "tesseract.py"), "stdin", "stdout", "-l", "eng+ara", "--psm", "1", "hocr"])
        self.assertEqual(tomllib.loads(parts["docker"]["line"])["program"], str(self.here.folder / "docker.py"))

    def test_nothing_is_there(self):
        self.here.letters = False
        self.winget()
        parts = self.parts()
        self.assertEqual({k: v["state"] for k, v in parts.items()}, {"python": "ready", "browser": "ready", "font": "not_set_up", "git": "not_set_up", "tesseract": "not_set_up", "docker": "not_set_up"})
        self.assertEqual(self.told["missing"], ["font", "git", "tesseract", "docker"])
        self.assertEqual({k for k, v in parts.items() if v["install"]}, set(needs.PACKAGES))
        for part in needs.PACKAGES:
            told = parts[part]["install"]
            self.assertTrue(all(told.values()), told)
            self.assertTrue(told["terms"].startswith("https://") and told["home"].startswith("https://"))
        self.assertEqual(self.here.asked(), [])

    def test_elsewhere_there_is_a_command_to_copy(self):
        self.here.letters = False
        for system, manager, wanted in (("linux", "apt", {"font", "git", "tesseract", "docker", "bwrap"}), ("linux", "dnf", {"font", "git", "tesseract", "docker", "bwrap"}), ("linux", "pacman", {"font", "git", "tesseract", "docker", "bwrap"}),
                                        ("darwin", "brew", {"git", "tesseract", "docker"}), ("linux", "brew", set())):
            with self.subTest(f"{system} {manager}"):
                self.here.system, self.here.ways = system, {}
                for path in self.here.folder.glob("*.py"):
                    path.unlink()
                self.here.put(manager, {})
                self.here.put("winget", {})
                parts = self.parts()
                self.assertEqual({k for k, v in parts.items() if v["copy"]}, wanted)
                self.assertTrue(all(manager in v["copy"] for v in parts.values() if v["copy"]))
                self.assertEqual([k for k, v in parts.items() if v["install"]], [])
                self.assertEqual(self.job("needs.install", state="failed", part="git", terms=True)["code"], 2)
        self.assertEqual(self.here.asked(), [])

    def test_what_a_person_has_to_do(self):
        def langs(*names):
            return {**SCANS, "--list-langs": 'List of available languages in "/data/" (1):\n' + "".join(f"{x}\n" for x in names)}
        for name, answers, why in (
                ("git", {"--version": "git version 2.37.9\n"}, "old"), ("git", {"--version": "git version 2.38.0\n"}, ""), ("git", {"--version": "git version 10.1\n"}, ""), ("git", {"--version": {"code": 3, "out": "git version 2.51.0"}}, "broken"), ("git", {"--version": "hello\n"}, "broken"),
                ("tesseract", langs("eng", "osd"), "arabic"), ("tesseract", langs("ara"), "english"), ("tesseract", langs("deu"), "languages"), ("tesseract", langs(), "languages"), ("tesseract", {"--version": SCANS["--version"]}, "broken"),
                ("docker", {**DOCKER, "version --format {{.Server.Version}}": {"code": 1, "err": "cannot connect"}}, "stopped"), ("docker", {**DOCKER, "context inspect --format {{.Endpoints.docker.Host}}": "tcp://192.0.2.1:2375\n"}, "remote"),
                ("docker", {**DOCKER, "context inspect --format {{.Endpoints.docker.Host}}": "ssh://somebody@example.invalid\n"}, "remote"), ("docker", {"--version": DOCKER["--version"]}, "broken")):
            with self.subTest(name=name, why=why), patch.object(needs, "Program", self.here.quick):
                self.here.put(name, answers)
                part = self.parts()[name]
                self.assertEqual((part["why"], part["state"]), (why, "needs_you" if why else "ready"))
                self.assertIsNone(part["install"])  # What is there is never installed again.
                self.assertNotIn(name, self.told["missing"])

    def test_docker_elsewhere_is_never_asked(self):
        self.here.put("docker", {**DOCKER, "context inspect --format {{.Endpoints.docker.Host}}": "tcp://192.0.2.1:2375\n"})
        self.parts()
        self.assertNotIn("version", [x[1][0] for x in self.here.asked()])
        self.here.put("docker", DOCKER)
        self.parts()
        self.assertIn("version", [x[1][0] for x in self.here.asked()])
        self.assertIn("DOCKER_HOST", self.here.asked()[-1][2])

    def test_the_way_to_arabic(self):
        self.here.put("tesseract", {**SCANS, "--list-langs": 'List of available languages in "/data/tess/" (1):\neng\n'})
        part = self.parts()["tesseract"]
        self.assertEqual((part["files"], Path(part["folder"]), part["data"]), (["ara.traineddata"], Path("/data/tess"), needs.DATA))
        self.assertEqual(tomllib.loads(part["line"])["command"][3:], ["-l", "eng", "hocr"])
        self.here.system = "linux"
        self.here.put("apt", {})
        self.assertIn("tesseract-ocr-ara", self.parts()["tesseract"]["copy"])

    def test_how_git_is_found(self):
        for way, why, adopted in (("path", "", 0), ("newer", "", 1), ("usual", "path", 0)):
            with self.subTest(way), patch.object(needs, "Program", self.here.quick):
                self.here.put("git", GIT, way)
                self.here.adopted.clear()
                self.assertEqual((self.parts()["git"]["why"], len(self.here.adopted)), (why, adopted))
        for way in ("newer", "usual"):  # A permission file names Tesseract with its whole path, so any place will do.
            self.here.put("tesseract", SCANS, way)
            self.assertEqual(self.parts()["tesseract"]["state"], "ready")

    def test_the_file_of_apple_that_is_no_git(self):
        self.here.system = "darwin"
        self.here.put("git", GIT)
        with patch.object(needs, "Path", lambda x: self.here.folder / "git.py" if x == "/usr/bin/git" else Path(x)):
            self.assertEqual(self.parts()["git"]["state"], "not_set_up")
            self.here.put("xcode-select", {"-p": {"code": 2}})
            self.assertEqual(self.parts()["git"]["state"], "not_set_up")
            self.assertNotIn("git", [x[0] for x in self.here.asked()])
            self.here.put("xcode-select", {"-p": "/Library/Developer\n"})
            self.assertEqual(self.parts()["git"]["state"], "ready")

    def test_one_of_two_is_enough(self):
        self.here.system = "linux"
        self.assertEqual(self.ask("needs.list")["missing"], ["git", "tesseract", "docker", "bwrap"])
        self.here.put("bwrap", BWRAP)
        self.assertEqual(self.ask("needs.list")["missing"], ["git", "tesseract"])

    def test_a_program_that_hangs_is_ended(self):
        beat = self.here.folder / "beat.txt"
        for name, question, answers in (("git", "--version", GIT), ("tesseract", "--list-langs", SCANS), ("docker", "context inspect --format {{.Endpoints.docker.Host}}", DOCKER)):
            with self.subTest(name):
                beat.unlink(missing_ok=True)
                self.whole().put(name, {**answers, question: {"seconds": 40}})
                for patience in (1.5, 10):  # On a busy computer a program can be ended before it did anything, and that shows nothing.
                    with patch.object(needs, "PATIENCE", patience):
                        began = time.monotonic()
                        self.assertEqual(self.parts()[name]["why"], "silent")
                        self.assertLess(time.monotonic() - began, patience + 18.5)
                    if beat.is_file():
                        break
                size = beat.stat().st_size
                time.sleep(0.4)
                self.assertEqual(beat.stat().st_size, size)

    @unittest.skipUnless(sys.platform == "win32", "taskkill belongs to Windows")
    def test_a_program_that_ended_is_not_ended_again(self):
        """`taskkill` takes most of a second and finds nothing of a program that is gone. The page asks six such questions."""
        for words, seconds, ends in (("print('done')", 30, 0), ("import time; time.sleep(60)", 0.5, 1)):
            with patch.object(process.subprocess, "run", side_effect=subprocess.run) as run:
                done = process.Program([sys.executable, "-c", words], seconds=seconds, limit=1000, env=process.environment(), cwd=Path(sys.executable).parent).run()
            self.assertEqual((run.call_count, done.stopped), (ends, "time" if ends else ""))

    def test_strange_answers_do_no_harm(self):
        evil = "\u202e\x1b]0;x\x07\x1b[31mgit version 2.51.0\x00\x08<img src=x onerror=alert(1)>"
        for told, state in ((evil.encode(), "ready"), ("git version 2.51.0\r\n".encode("utf-16"), "ready"), ("git version 2.51.0\r\n".encode("utf-16-le"), "ready"), (bytes(range(256)) * 50, "needs_you"), (b"", "needs_you"),
                            ({"out": "git version 2.51.0 ", "times": 200_000}, "needs_you"), ("git version " + "9" * 50_000, "needs_you"), ("إصدار 2.51".encode("cp1256"), "needs_you")):
            with self.subTest(str(told)[:40]):
                self.here.put("git", {"--version": told})
                part = self.parts()["git"]
                self.assertEqual(part["state"], state)
                self.assertRegex(part["version"], r"\A(2\.51\.0)?\Z")
        self.here.put("tesseract", {**SCANS, "--list-langs": 'in "' + "x" * 60_000 + '\u202e"\neng\nara\n<b>\n' + "y" * 100})
        part = self.parts()["tesseract"]
        self.assertEqual(part["state"], "ready")
        self.assertLessEqual(len(part["folder"]), 1000)
        self.assertTrue(all(x.isprintable() for x in json.dumps(part, ensure_ascii=False)))
        self.assertEqual(needs.rows_of("  \u2588\u2588\u2592 12 MB / 60 MB\r  \u2588 13 MB / 60 MB\r\n".encode()), ["12 MB / 60 MB", "13 MB / 60 MB"])


class GateTests(NeedsCase):
    """Nothing but the fixed list ever runs."""

    def test_the_commands_word_by_word(self):
        """A change here is a change of what a click does on the computer of a person. Check the package with `winget show` first."""
        end = "--no-upgrade --accept-package-agreements --disable-interactivity"
        self.assertEqual({k: needs.shown(x) for k, x in needs.PACKAGES.items()}, {
            "git": f"winget install --id Git.Git --exact --source winget {end}",
            "tesseract": f"winget install --id tesseract-ocr.tesseract --exact --source winget --custom /LANGUAGES=ara {end}",
            "docker": f"winget install --id Docker.DockerDesktop --exact --source winget {end}"})

    def test_a_look_only_asks(self):
        """With the real way of looking. Whatever is on this computer, only questions of the list are started, and none of them runs in this test."""
        seen = []

        def program(command, **given):
            seen.append((Path(command[0]).stem.casefold(), tuple(command[1:])))
            self.assertLessEqual((given["seconds"], given["limit"]), (10, 64 * 1024))
            answer = {**GIT, **DOCKER, **SCANS}.get(" ".join(command[1:]), "") if seen[-1][1] != ("--version",) else f"git version 2.51 tesseract 5.5 docker version 29.1 bubblewrap 1.1"
            return Mock(run=lambda: Done(0, answer.encode(), b""))

        class Real(type(self.here).__mro__[1]):
            def where(self, name):
                return Path(f"/programs/{name}"), "path"

            def shelf(self):
                return Shelf([], [])
        with patch.object(needs, "Program", program), patch.object(needs.subprocess, "Popen", side_effect=AssertionError("started")):
            for system in ("win32", "linux", "darwin"):
                real = Real()
                real.system = system
                needs.look(real)
        self.assertEqual({x for x, _ in seen}, {"git", "tesseract", "docker", "bwrap"})
        for name, words in seen:
            self.assertIn(words, needs.ASKS[name])
        questions = " ".join(w for words in needs.ASKS.values() for x in words for w in x)
        self.assertNotRegex(questions, r"install|update|upgrade|pull|fetch|clone|run|login|start|remove|config\b")

    def test_no_other_question_is_started(self):
        self.whole()
        for name, words in (("git", ("clone", "x")), ("git", ("--version", "x")), ("docker", ("pull", "x")), ("winget", ("--version",)), ("cmd", ("/c", "x")), ("git", ())):
            with self.subTest(words), self.assertRaises(NotPermitted):
                self.here.ask(name, self.here.folder / "git.py", *words)
        self.assertEqual(self.here.asked(), [])

    def test_a_request_names_a_part_and_nothing_else(self):
        self.winget(makes=["git"])
        self.here.put("git", GIT, later=True)
        for given in ({"part": "python"}, {"part": "font"}, {"part": "Git.Git"}, {"part": "git; calc"}, {"part": ""}, {"part": ["git"]}, {"part": "git", "command": "calc"}, {"part": "git", "id": "Evil.Package"}, {}):
            with self.subTest(given):
                self.assertFalse(self.call("/api/start/needs.install", **{"terms": True, **given})["ok"])
        self.assertFalse(self.call("/api/start/needs.install", part="git")["ok"])
        self.assertFalse(self.call("/api/ask/needs.install", part="git", terms=True)["ok"])
        self.assertIn("terms", self.job("needs.install", state="failed", part="git", terms=False)["error"])
        self.assertEqual(self.here.asked(), [])
        self.assertRaises(NotPermitted, needs.install, self.here, "bwrap", lambda *_: None, lambda: False)
        self.assertRaises(KeyError, self.here.install, self.here.folder / "winget.py", "Evil.Package", lambda *_: None, lambda: False)
        self.install()  # The same request without a mistake does start it.
        self.assertIn("winget", [x[0] for x in self.here.asked()])

    def test_elsewhere_nothing_is_installed(self):
        """Also if a program there has the name of `winget`."""
        self.winget()
        for system in ("linux", "darwin"):
            self.here.system = system
            self.assertIn("only on Windows", self.job("needs.install", state="failed", part="git", terms=True)["error"])
            self.assertEqual({x["install"] for x in self.parts().values()}, {None})
        self.assertEqual(self.here.asked(), [])

    def test_one_place_starts_an_installation(self):
        source = Path(needs.__file__).read_text(encoding="utf-8")
        calls = [ast.unparse(n.func) for n in ast.walk(ast.parse(source)) if isinstance(n, ast.Call)]
        self.assertEqual([x for x in calls if x.startswith("subprocess.") or x == "Program"], ["subprocess.list2cmdline", "subprocess.Popen", "Program"])
        for word in ("shell=", "os.system", "os.popen", "startfile", "ShellExecute", "runas", "urlopen", "--force", "--ignore-security-hash", "--accept-source-agreements"):
            self.assertNotIn(word, source)
        actions = Path(needs.__file__).with_name("actions") / "needs.py"
        self.assertNotIn("subprocess", actions.read_text(encoding="utf-8"))


class InstallTests(NeedsCase):
    def test_what_is_shown_is_what_runs(self):
        for part, answers in (("git", GIT), ("tesseract", SCANS), ("docker", DOCKER)):
            with self.subTest(part):
                self.winget(makes=[part], out="Successfully installed\r\n")
                self.here.put(part, answers, later=True)
                shown = self.parts()[part]["install"]["command"]
                told = self.install(part)
                self.assertEqual((told["end"], told["found"], told["ready"], told["code"]), ("done", True, True, ""))
                self.assertEqual([" ".join(["winget", *x[1]]) for x in self.here.asked() if x[0] == "winget"][-1], shown)
                self.assertEqual(self.parts()[part]["state"], "ready")

    def test_nobody_gets_the_secrets(self):
        self.winget(makes=["git"])
        self.here.put("git", GIT, later=True)
        with patch.dict(os.environ, {"INVENTED_TOKEN": "x", "GITHUB_TOKEN": "x"}):
            self.install()
            self.parts()
        self.assertLessEqual({"winget", "git"}, {x[0] for x in self.here.asked()})
        for name, _, variables in self.here.asked():
            self.assertEqual([x for x in variables if "TOKEN" in x], [], name)
            self.assertTrue({"PATH", "Path"} & set(variables))

    def test_success_that_is_none(self):
        """The installer says success, and the program is not there. This is never told as done."""
        self.winget(out="Successfully installed")
        told = self.install(code=3)
        self.assertEqual((told["end"], told["found"], told["said"]), ("done", False, "Successfully installed"))

    def test_a_failure_with_a_program_that_is_there(self):
        self.winget(makes=["git"], code=1, out="a\r\nit \x1b[31mfailed\x1b[0m \u202e badly")
        self.here.put("git", GIT, later=True)
        told = self.install()
        self.assertEqual((told["end"], told["found"], told["code"], told["said"]), ("failed", True, "0x00000001", "a it failed badly"))

    def test_how_long_it_is_told(self):
        self.winget(code=1)
        self.install(code=3)
        self.assertEqual(self.ask("needs.list")["ended"]["git"]["end"], "failed")  # Again, because nothing changed.
        self.here.put("git", GIT)
        self.assertEqual(self.ask("needs.list")["ended"], {})
        (self.here.folder / "git.py").unlink()
        self.assertEqual(self.ask("needs.list")["ended"], {})
        self.winget(makes=["git"])
        self.here.put("git", GIT, later=True)
        self.assertEqual(self.install()["end"], "done")
        self.assertEqual(self.ask("needs.list")["ended"], {})

    def test_nothing_starts_if_it_is_there(self):
        self.winget()
        self.here.put("git", GIT)
        self.assertEqual(self.install()["end"], "already")
        self.assertNotIn("winget", [x[0] for x in self.here.asked()])

    def test_without_winget(self):
        parts = self.parts()
        self.assertEqual((self.told["winget"], parts["git"]["install"], parts["git"]["page"]), (False, None, needs.PAGES["git"]))
        self.assertEqual(self.install(code=3)["end"], "nowinget")
        self.winget()
        with patch.object(self.here, "command", lambda place: [str(self.here.folder / "nothing")]):
            self.assertEqual(self.install(code=3)["end"], "nostart")

    def test_how_it_ends(self):
        for code, words, end in ((0, "", "done"), (0x8A150061, "", "already"), (0x8A15010C, "", "refused"), (0x800704C7, "", "refused"), (0x800704C7 - 2 ** 32, "", "refused"), (0x8A150006, "Installer failed with exit code: 1223", "refused"),
                                 (0x8A150006, "Installer failed with exit code: 1", "installer"), (0x80072EE7, "", "offline"), (0x8A150107, "", "offline"), (0x8A150008, "", "download"), (0x8A150011, "", "unsafe"), (0x8A150041, "", "terms"), (0x8A150046, "", "source"),
                                 (0x8A150102, "", "busy"), (0x8A150105, "", "space"), (0x8A150109, "", "restart"), (0x8A15010A, "", "restart_first"), (0x8A15010F, "", "policy"), (0x8A150010, "", "unfit"), (0x8A150014, "", "gone"), (0x8A150002, "", "old"),
                                 (1, "exit code 1223", "failed"), (0x12345678, "", "failed"), (None, "", "limit")):
            with self.subTest(code=code, words=words):
                self.assertEqual(needs.ended(code, words), end)
                with patch.object(self.here, "install", lambda *_, code=code, words=words: (code, words)):
                    self.winget()
                    told = self.install(code=3)
                self.assertEqual((told["end"], told["found"]), (end, False))
                self.assertRegex(told["code"], r"\A(0x[0-9A-F]{8})?\Z")

    def test_stopping(self):
        """`winget` is ended. What it started goes on, because half an installation would do harm."""
        self.winget(seconds=60, out="12 MB / 60 MB\r", starts="import os, sys, time; from pathlib import Path; made = Path('half.txt').absolute(); made.touch(); os.chdir(Path(sys.executable).parent); time.sleep(3); made.rename(made.with_name('whole.txt'))")  # When the file is there, nothing of it holds the folder of the test any more.
        ident = self.call("/api/start/needs.install", part="git", terms=True)["job"]
        until = time.monotonic() + 30
        while not (now := self.ask("needs.now")).get("said"):
            self.assertLess(time.monotonic(), until)
            time.sleep(0.05)
        self.assertEqual((now["part"], now["step"], now["said"]), ("git", "install", "12 MB / 60 MB"))
        self.assertEqual(self.ask("needs.list")["now"]["part"], "git")
        self.call(f"/api/jobs/{ident}/stop")
        while (told := json.loads(self.send("GET", f"/api/jobs/{ident}")[2]))["state"] == "running":
            self.assertLess(time.monotonic(), until)
            time.sleep(0.05)
        self.assertEqual((told["state"], told["code"]), ("stopped", 130))
        self.assertEqual(self.ask("needs.list")["ended"]["git"]["end"], "stopped")
        self.assertIn("goes on by itself", told["error"])
        size = (self.here.folder / "beat.txt").stat().st_size
        self.assertEqual(self.ask("needs.now"), {})
        while not (self.here.folder / "whole.txt").is_file():
            self.assertLess(time.monotonic(), until)
            time.sleep(0.05)
        self.assertEqual((self.here.folder / "beat.txt").stat().st_size, size)

    def test_it_never_takes_forever(self):
        self.winget(seconds=60)
        with patch.object(needs, "LONGEST", 1):
            self.assertEqual(self.install(code=3)["end"], "limit")


class ComputerTests(unittest.TestCase):
    """The real way of looking, without starting anything."""

    def test_where(self):
        here = needs.Computer()
        self.assertEqual(here.where("kazproof-invented-program"), (None, ""))
        self.assertEqual(needs._registry(r"SOFTWARE\KazProof invented", "x"), [])
        self.assertEqual(here.command(Path("a")), ["a"])

    def test_folders_that_are_none(self):
        here = needs.Computer()
        self.assertIsNone(here._first("python", ("", " ", ".", "relative", "%NOT_SET_ANYWHERE%\\x", "\0")))
        folder = Path(sys.executable).parent
        name = Path(sys.executable).stem if sys.platform == "win32" else Path(sys.executable).name
        with chdir(folder):  # Here such a program would be the one of whoever filled this folder.
            self.assertIsNone(here._first(name, ("", ".", f"..{os.sep}{folder.name}")))
            self.assertEqual(here._first(name, ("", ".", f' "{folder}" ')), Path(sys.executable))

    def test_adopting_a_folder(self):
        with patch.dict(os.environ, {"PATH": "a"}):
            needs.Computer().adopt(Path("b"))
            self.assertEqual(os.environ["PATH"], os.pathsep.join(("a", "b")))


class StyleTests(unittest.TestCase):
    def test_every_style_is_only_for_this_page(self):
        """All areas share one window, so a style of this one must not change a page or a question of another."""
        text = re.sub(r"/\*.*?\*/", "", (server.WEB / "looks/needs.css").read_text(encoding="utf-8"), flags=re.DOTALL)
        rules = [x.strip() for group in re.findall(r"([^{}]+)\{", text) for x in group.split(",") if not x.strip().startswith("@")]
        self.assertGreater(len(rules), 10)
        self.assertEqual([x for x in rules if not re.match(r"\.need(?![\w-])|\.needs-", x)], [])


class SentenceTests(unittest.TestCase):
    """Whatever the server can say has a sentence, and every sentence is used."""

    def test_every_word_has_its_sentence(self):
        texts = set(json.loads((server.WEB / "texts/needs.en.json").read_text(encoding="utf-8")))
        source = Path(needs.__file__).read_text(encoding="utf-8")
        page = (server.WEB / "pages/needs.js").read_text(encoding="utf-8")
        whys = {"silent", "broken", *re.findall(r'why = "(\w+)"', source), "arabic", "english", "languages", "stopped"}
        ends = {*needs.ENDS.values(), *re.findall(r'end(?:, words)? = "(\w+)"', source), "installer", "failed", "limit", "unfound", "hidden", "stopped", "nevertheless"}
        used = {f"needs.why.{x}" for x in whys} | {f"needs.end.{x}" for x in ends} | {f"needs.{x}.{y}" for x in needs.PARTS for y in ("for", "without")} | {f"needs.{x}.note" for x in needs.PACKAGES} | {f"needs.{x}.line" for x in ("tesseract", "docker", "bwrap")}
        used |= {f"needs.state.{x}" for x in (needs.READY, needs.NEEDS_YOU, needs.NOT_SET_UP)} | {f"needs.language.{x}" for x in needs.READS} | {"needs.browser.name", "needs.font.name"}
        used |= {x for x in re.findall(r'"(needs\.[\w.]+)"', page) if x not in ("needs.list", "needs.now", "needs.install")} | {"needs.install"}
        self.assertEqual(used ^ texts, set())


@unittest.skipUnless(CHROME, "needs Chrome or Edge")
class PageTests(NeedsCase):
    def open(self, page: Browser, path: str = "/needs") -> None:
        page.open(self.address(path))
        page.wait("!!(document.body.dataset.ready && document.querySelector('.need'))")

    def test_installing_with_a_click(self):
        self.winget(makes=["git"], seconds=1.5, out="12 MB / 60 MB")
        self.here.put("git", GIT, later=True)
        with Browser() as page:
            self.open(page)
            self.assertIn("Not set up: Git, Tesseract, and Docker", page.text(".needs-sum"))
            card = ".need[data-part=git]"
            page.click(f"{card} button", "Install…")
            shown = page.wait("document.querySelector('dialog')?.innerText")
            for part in ("winget install --id Git.Git --exact --source winget", "The Git Development Community", "https://gitforwindows.org/", "LICENSE.txt", "downloads the program", "Windows may ask"):
                self.assertIn(part, shown)
            self.assertTrue(page.js("document.querySelector('dialog .primary').disabled"))
            page.press("Escape")
            page.wait("!document.querySelector('dialog')")
            self.assertEqual(self.here.asked(), [])
            page.click(f"{card} button", "Install…")
            self.assertEqual(page.wait("document.activeElement.type"), "checkbox")
            page.press(" ")
            page.click("dialog .primary", "Install")
            page.wait(f"document.querySelector('{card}').innerText.includes('12 MB / 60 MB')")
            self.assertTrue(page.js("document.querySelector('.need[data-part=docker] button').disabled"))
            page.wait(f"document.querySelector('{card}').innerText.includes('Git was installed, and KazProof found it.')")
            self.assertEqual(page.js("document.activeElement.id"), "needs-git")
            self.assertEqual(page.errors, [])
            self.assertEqual([x for x in page.asked if not x.startswith((f"http://127.0.0.1:{self.port}/", "about:"))], [])
        self.assertEqual([x[0] for x in self.here.asked()].count("winget"), 1)

    def test_the_command_is_in_view(self):
        """Whoever accepts something has seen it, also in a low window and in both languages."""
        self.winget()
        for language in ("en", "ar"):
            self.ask("person.set", language=language)
            with Browser() as page:
                page.size(1280, 900)
                self.open(page)
                page.click(".need[data-part=tesseract] button")
                page.wait("!!document.querySelector('dialog')")
                self.assertTrue(page.js("(() => { const x = document.querySelector('dialog'); return x.scrollHeight <= x.clientHeight + 1; })()"), "the whole question fits")
                page.press("Escape")
                page.wait("!document.querySelector('dialog')")
                page.size(700, 420)
                page.click(".need[data-part=tesseract] button")
                page.wait("!!document.querySelector('dialog')")
                self.assertTrue(page.js("(() => { const x = document.querySelector('dialog').getBoundingClientRect(), y = document.querySelector('dialog code').getBoundingClientRect(); return y.top >= x.top && y.bottom <= x.bottom; })()"))
                page.press("Escape")
                page.wait("!document.querySelector('dialog')")

    def test_what_was_found_counts(self):
        """The page never repeats a success that KazProof does not find, and tells what is there in spite of a failure."""
        self.here.put("git", GIT, later=True)
        with Browser() as page:
            self.open(page)
            for plan, tone, words in (({"code": 0}, "error", "but KazProof does not find Git"), ({"code": 0x8A150061 - 2 ** 32}, "error", "already installed, but KazProof does not find it"),
                                      ({"code": 1, "makes": ["git"]}, "error", "KazProof found Git nevertheless.")):
                self.winget(**plan)
                page.click("h1 ~ .row button", "Check again")
                page.click(".need[data-part=git] button", "Install…")
                page.click("dialog input")
                page.click("dialog .primary")
                page.wait(f"!!document.querySelector('.need[data-part=git] .ended')?.innerText.includes({json.dumps(words)})")
                self.assertEqual(page.js("document.querySelector('.ended .state').dataset.tone"), tone)
            self.assertNotIn("was installed, and KazProof found it", page.text("main"))
            self.assertEqual(page.js("document.querySelector('.need[data-part=git] .head .state').dataset.tone"), "ok")

    def test_a_failure_and_another_page(self):
        self.winget(seconds=1.5, code=1, out="<img src=x> no")
        with Browser() as page:
            self.open(page)
            for _ in range(2):
                page.click(".need[data-part=docker] button", "Install…")
                page.click("dialog input")
                page.click("dialog .primary")
                page.wait("!document.querySelector('dialog')")
                if _:
                    page.js("location.hash = '#/'")  # Whoever leaves the page gets the answer as well.
                    self.assertIn("Docker was not installed", page.wait("document.getElementById('said').innerText"))
                else:
                    self.assertIn("<img src=x> no", page.wait("document.querySelector('.need[data-part=docker] .ended details')?.textContent"))
                    self.assertIn("0x00000001", page.js("document.querySelector('.ended details').textContent"))
            self.assertEqual((page.js("document.querySelectorAll('.need img').length"), page.errors), (0, []))

    def test_another_page_sends_somebody_to_one_part(self):
        with Browser() as page:
            page.size(1000, 420)
            for part, there in (("docker", "needs-docker"), ("nothing", "")):
                page.open(self.address(f"/needs/{part}"))
                page.wait("document.body.dataset.ready && !!document.getElementById('needs-git')")
                if there:
                    page.wait(f"document.activeElement.id === '{there}'")
                    self.assertTrue(page.js(f"(() => {{ const r = document.getElementById('{there}').getBoundingClientRect(); return r.top >= 0 && r.bottom <= innerHeight; }})()"))
            self.assertEqual(page.errors, [])

    def test_a_page_that_comes_later(self):
        self.winget(makes=["git"], seconds=4)
        self.here.put("git", GIT, later=True)
        self.call("/api/start/needs.install", part="git", terms=True)
        until = time.monotonic() + 20
        while not self.ask("needs.now"):
            self.assertLess(time.monotonic(), until)
        with Browser() as page:
            self.open(page)
            self.assertRegex(page.text(".need[data-part=git]"), "is being installed|Looking what is there now")
            page.wait("!!document.querySelector('.need[data-part=git] [data-tone=ok]')")

    def test_every_state_in_both_languages(self):
        self.here.put("git", {"--version": "git version 2.30.0\n"})
        self.here.put("tesseract", {**SCANS, "--list-langs": 'List of available languages in "/data/tess/" (1):\neng\n'})
        with Browser(width=400) as page:
            for language, words in (("en", ("Needs you", "Not set up", "ara.traineddata", "Optional")), ("ar", ("يحتاج إليك", "غير مُعَدّ", "ara.traineddata", "اختياري"))):
                self.ask("person.set", language=language)
                for system in ("win32", "linux"):
                    self.here.system = system
                    self.here.put("winget" if system == "win32" else "apt", {})
                    page.open("about:blank")
                    self.open(page)
                    self.assertLessEqual(page.js("document.documentElement.scrollWidth"), 400)
                    for word in words if system == "win32" else words[:2]:
                        self.assertIn(word, page.text("main"))
                    self.assertNotRegex(page.text("main"), r"needs\.\w|undefined|\{\w+\}")
                self.assertIn("sudo apt install docker.io", page.text("main"))
                copying = "document.querySelector('.need .command button')"  # Its sign stands in line with its word, and not on it.
                self.assertTrue(page.js(f"(() => {{ const [x, y] = [...{copying}.children].map(n => n.getBoundingClientRect()); return Math.min(Math.abs(x.right - y.left), Math.abs(y.right - x.left)) >= 4; }})()"))
                self.assertFalse(page.js("[...document.querySelectorAll('.need button')].some(b => b.innerText.includes('…'))"))
            self.assertEqual(page.errors, [])


if __name__ == "__main__":
    unittest.main()
