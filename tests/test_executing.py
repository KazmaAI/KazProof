"""Executing examples: what is needed before, what the place holds back, how a result is judged, and that nothing is left behind."""
from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timedelta, timezone
from decimal import Decimal
import io
import json
from pathlib import Path
import shutil
import sys
import tarfile
import threading
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests")]

from kazproof.app import executing
from kazproof.assist.process import Done
from kazproof.domain.errors import Conflict, NotPermitted
from kazproof.execute import bundle, examples, place
from kazproof.execute.examples import Attempt, attempt, kept, unmet, verdict
from kazproof.execute.place import Bubblewrap, Docker, Facts, Place
from kazproof.extract.commands import session
from kazproof.permissions import Execution
from kazproof.project import Expected, load_project
from kazproof.storage.store import LEASE, RunHandle, Store
from support.project import ProjectCase, source_toml

WHEN = datetime(2027, 12, 31, tzinfo=timezone.utc)
PAGE = """# Export

Write the rows of a file as text, with `rows.py`:

```sh
python rows.py data.csv --as csv
```

This prints:

```text
name,rows
data.csv,3
```
"""
ROWS = """import argparse
p = argparse.ArgumentParser()
p.add_argument("file")
p.add_argument("--as", dest="form", choices=["csv", "json"], required=True)
a = p.parse_args()
n = sum(1 for _ in open(a.file))
print("name,rows\\n%s,%d" % (a.file, n))
open("done.txt", "w").write("finished %d" % n)
"""
EXAMPLE = """
[[examples]]
id = "rows"
source = "docs"
path = "export.md"
block = "rows.py"
file = "example.sh"
run = ["sh", "example.sh"]
files = [{ source = "product", path = "." }]
expect = { shown = "name,rows", files = { "done.txt" = ["finished 3"] } }
controls = [
  { id = "wrong-format", replace = "csv --as csv", by = "csv --as cvs", because = ["invalid choice"] },
  { id = "no-data", without = "data.csv" },
]
"""


def rule(**changes) -> Execution:
    return Execution(**{**dict(name="local", isolation="docker", program="docker", examples=("rows",), sources=("docs", "product"), until=WHEN, image="python:3.12-slim"), **changes})


def held(kind: str = "docker", **changes: str | None) -> Facts:
    """What a place tells that holds. `None` leaves a line out."""
    facts = {"user": "65534", "CapEff": "0000000000000000", "CapBnd": "0000000000000000", "NoNewPrivs": "1", "Seccomp": "2", "link": "lo", "storage": "/work 65536", "variable": "PATH", "outside": "hidden", "seen": "3", "mount": "/ ro,relatime", "end": "yes",
             **({"memory.max": "536870912", "memory.swap.max": "0", "pids.max": "64"} if kind == "docker" else {"processes": "64", "address": "536870912", "cpu": "60"}), **{k.replace("__", "."): v for k, v in changes.items()}}
    return Facts((*((k, v) for k, v in facts.items() if v is not None), ("storage", "/tmp 65536"), ("variable", "HOME")))


def packed(files: dict[str, bytes]) -> bytes:
    return bundle.pack({f"out/{k}": v for k, v in files.items()})


class ProbeTests(unittest.TestCase):
    """What a place says about itself. Anything that is missing counts as wrong."""

    def places(self):
        docker, sandbox = Docker(rule(), "w"), Bubblewrap(rule(isolation="bwrap"), "w")
        docker.given = ["PATH", "PYTHON_VERSION"]
        return {"docker": docker, "bwrap": sandbox}

    def test_a_place_that_holds(self):
        for kind, item in self.places().items():
            self.assertEqual(item.problems(held(kind)), [])

    def test_every_single_hole_is_a_refusal(self):
        holes = {"user": ("0", None, "x"), "CapEff": ("00000000a80425fb", None), "CapBnd": ("0000000000000001", None), "NoNewPrivs": ("0", None), "link": ("eth0", None), "writable": ("/",), "variable": ("AWS_SECRET", None), "outside": ("visible", None), "mount": ("/home ro", "/mnt/c ro", "/workspace ro", "/ rw,relatime", "/ rw,errors=remount-ro", "/", None),
                 "socket": ("/var/run/docker.sock",), "seen": ("300", None), "end": (None,), "storage": ("/work 9999999", None, "/work -")}
        own = {"docker": {"Seccomp": ("0", None), "memory__max": ("max", None, "536870913"), "memory__swap__max": ("max", None, "4096"), "pids__max": ("max", None, "65")},
               "bwrap": {"processes": ("unlimited", None, "65"), "address": ("unlimited", None), "cpu": ("unlimited", None, "61")}}
        for kind, item in self.places().items():
            for name, values in {**holes, **own[kind]}.items():
                for value in values:
                    with self.subTest(kind, name=name, value=value):
                        self.assertEqual(len(item.problems(held(kind, **{name: value}))), 1)

    def test_a_second_hole_beside_what_is_right(self):
        for name, value in (("link", "eth0"), ("mount", "/home ro"), ("mount", "/sys rw"), ("variable", "TOKEN"), ("writable", "/etc")):
            for kind, item in self.places().items():
                with self.subTest(kind, name=name):
                    self.assertEqual(len(item.problems(Facts((*held(kind).rows, (name, value))))), 1)
        large = Facts(tuple((k, "/tmp 999999") if v.startswith("/tmp") else (k, v) for k, v in held().rows))
        self.assertEqual(self.places()["docker"].problems(large), ["its storage in /tmp is not limited"])

    def test_everything_that_closes_the_place_is_asked_for(self):
        docker, sandbox = self.places().values()
        docker.image = "sha256:1"
        words = " ".join(docker.command("kazproof-1"))
        for option in ("--rm", "--pull never", "--network none", "--read-only", "--user 65534:65534", "--cap-drop ALL", "--security-opt no-new-privileges", "--memory 512m --memory-swap 512m", "--pids-limit 64", "--cpus 1", "--ipc none", "--log-driver none", "--label kazproof.workspace=w"):
            self.assertIn(f" {option} ", words)
        self.assertTrue(words.endswith(" --entrypoint sh sha256:1"))  # The image that was looked at, whatever its name means later.
        self.assertRegex(words, r"--tmpfs /work:rw,exec,nosuid,nodev,size=64m,\S+ --tmpfs /tmp:rw,exec,nosuid,nodev,size=64m")
        words = " ".join(sandbox.command("kazproof-1"))
        for option in ("--unshare-all", "--die-with-parent", "--new-session", "--clearenv", "--cap-drop ALL", "--ro-bind /usr /usr", "--remount-ro /dev", "--remount-ro / --", "--as=536870912", "--nproc=64", "--cpu=60", "--core=0"):
            self.assertIn(f" {option} ", words)
        self.assertNotIn(" --bind", words)

    def test_the_variables_of_the_image_are_its_own(self):
        for kind, wrong in (("docker", []), ("bwrap", ["it sees variables that are not its own, such as PYTHON_VERSION"])):
            facts = Facts((*held(kind).rows, ("variable", "PYTHON_VERSION")))
            self.assertEqual(self.places()[kind].problems(facts), wrong)


class PreparingTests(unittest.TestCase):
    """What docker and bwrap answer before anything is started."""

    IMAGE = {"Id": "sha256:1", "Os": "linux", "Config": {"Env": ["PATH=/bin", "PYTHON_VERSION=3"]}}

    def prepare(self, kind=Docker, **answers) -> Place:
        told = {"context": b"npipe:////./pipe/docker\n", "image": json.dumps(self.IMAGE).encode(), "ps": b"", "--version": b"bubblewrap 1\n", "rm": b"", **answers}
        found = kind(rule(), "w")
        found.asked = lambda *args: told[args[0]] if isinstance(told[args[0]], Done) else Done(0, told[args[0]], b"")
        found.prepare()
        return found

    def test_docker_on_this_computer(self):
        found = self.prepare()
        self.assertEqual((found.image, found.given, found.about["image"]), ("sha256:1", ["PATH", "PYTHON_VERSION"], "python:3.12-slim"))
        self.assertEqual((found.variables()["DOCKER_HOST"], Path(found.variables()["DOCKER_CONFIG"]).name), ("npipe:////./pipe/docker", "settings"))
        self.assertNotIn("DOCKER_CONFIG", Docker(rule(), "w").variables())

    def test_docker_that_cannot_be_used(self):
        failed = Done(1, b"", b"first\nCannot connect\n")
        for answers, told in (({"context": b"tcp://10.0.0.1:2375"}, "on another computer"), ({"context": b"ssh://build"}, "on another computer"), ({"context": b""}, "on another computer"), ({"context": failed}, "docker does not answer: Cannot connect"),
                              ({"image": failed}, "KazProof loads none from elsewhere"), ({"image": b"[]"}, "nothing usable"), ({"image": b"no"}, "nothing usable"), ({"image": json.dumps({**self.IMAGE, "Os": "windows"}).encode()}, "is for windows"),
                              ({"image": json.dumps({**self.IMAGE, "Config": {"Volumes": {"/data": {}}}}).encode()}, "asks for storage of its own")):
            with self.subTest(told), self.assertRaisesRegex(NotPermitted, told):
                self.prepare(**answers)

    def test_only_an_answer_shows_that_a_container_is_gone(self):
        found = self.prepare()
        self.assertEqual(found.clean("kazproof-1"), "")
        with patch.object(place, "GONE", 0):
            self.assertIn("docker does not answer: Cannot connect", self.prepare(ps=Done(1, b"", b"Cannot connect")).clean("kazproof-1"))
            self.assertIn("kazproof-1 is still there", self.prepare(ps=b"kazproof-1\n").clean("kazproof-1"))
        self.assertEqual(self.prepare(ps=b"kazproof-0123456789abcdef\nother\nkazproof-1\n").leftovers(), ["kazproof-0123456789abcdef"])

    def test_bwrap(self):
        with patch.object(sys, "platform", "linux"):
            self.assertEqual(self.prepare(Bubblewrap).about, {"kind": "bwrap", "version": "bubblewrap 1"})
            with self.assertRaisesRegex(NotPermitted, "bwrap does not start: no such thing"):
                self.prepare(Bubblewrap, **{"--version": Done(1, b"", b"no such thing")})
        with patch.object(sys, "platform", "win32"), self.assertRaisesRegex(NotPermitted, "only on Linux"):
            self.prepare(Bubblewrap)

    def test_processes_get_a_moment_to_end(self):
        with patch.object(place, "_running", side_effect=[[7, 8], [8], []]):
            self.assertEqual(Bubblewrap(rule(), "w").clean("kazproof-1"), "")
        with patch.object(place, "_running", return_value=[8]), patch.object(place, "GONE", 0):
            self.assertEqual(Bubblewrap(rule(), "w").clean("kazproof-1"), "processes of kazproof-1 are still running (8)")


class RemovalTests(unittest.TestCase):
    """Docker can still be making a container when the program that asked for it is gone."""

    def clean(self, *seen: list[str], late: bool) -> tuple[str, list[str], float]:
        docker, answers, asked = Docker(rule(), "w"), list(seen), []
        docker._present = lambda *_: answers.pop(0) if answers else []
        docker.asked = lambda *args: asked.append(args[0]) or Done(0, b"", b"")
        started = time.monotonic()
        with patch.object(place, "LATE", 1):
            return docker.clean("kazproof-1", late=late), asked, time.monotonic() - started

    def test_a_place_that_appears_later_is_removed(self):
        left, asked, seconds = self.clean([], [], ["kazproof-1"], [], late=True)
        self.assertEqual((left, asked), ("", ["rm"]))
        self.assertGreater(seconds, 0.9)

    def test_a_run_that_ended_by_itself_leaves_no_doubt(self):
        self.assertLess(self.clean([], late=False)[2], 0.5)
        self.assertEqual(self.clean(["kazproof-1"], [], late=False)[:2], ("", ["rm"]))

    def test_one_that_stays_is_told(self):
        with patch.object(place, "GONE", 0.3):
            self.assertEqual(self.clean(*[["kazproof-1"]] * 50, late=True)[0], "the container kazproof-1 is still there (kazproof-1)")


class BundleTests(unittest.TestCase):
    def test_what_would_break_a_reader(self):
        """Everything that an example can write to the pipe ends as something that cannot be read, and never as a failure of KazProof."""
        long = tarfile.TarInfo("././@LongLink")
        long.type, long.size = tarfile.GNUTYPE_LONGNAME, 1
        chained = (long.tobuf(tarfile.GNU_FORMAT) + b"x".ljust(512, b"\0")) * 5000
        odd = tarfile.TarInfo("out/files/x")
        name = bytearray(odd.tobuf(tarfile.GNU_FORMAT))
        name[10:11] = b"\xff"
        name[148:156] = b" " * 8
        name[148:156] = b"%06o\0 " % sum(name)
        for data in (chained, bytes(name) + b"\0" * 1024):
            with self.subTest(data[:20]), self.assertRaisesRegex(bundle.Broken, "is no archive"):
                bundle.unpack(data)
            self.assertIn("what came back is no archive", attempt(Done(0, data, b""), rule(), Decimal(1)).broken)

    def test_numbers_in_other_signs_are_none(self):
        for size in ("²", "١٢٣", "9" * 5000, "-1", ""):
            with self.subTest(size[:5]):
                facts = Facts((*((k, v) for k, v in held().rows if k != "storage"), ("storage", f"/work {size}"), ("storage", "/tmp 65536")))
                self.assertIn("its storage in /work is not limited", Docker.problems(Played(rule(), "w"), facts))
                self.assertIsNone(Facts((("n", size),)).number("n"))

    def test_there_and_back(self):
        files = {"in/a.txt": "أهلا".encode(), "in/b/c": b"\0\xff", "keep": b""}
        self.assertEqual(bundle.unpack(bundle.pack(files)), files)
        self.assertEqual(bundle.pack(files), bundle.pack(dict(reversed(files.items()))))

    def test_only_ordinary_files_come_back(self):
        stream = io.BytesIO()
        with tarfile.open(fileobj=stream, mode="w") as archive:
            for name, kind in (("link", tarfile.SYMTYPE), ("hard", tarfile.LNKTYPE), ("pipe", tarfile.FIFOTYPE), ("disk", tarfile.BLKTYPE), ("folder", tarfile.DIRTYPE)):
                item = tarfile.TarInfo(name)
                item.type, item.linkname = kind, "/etc/passwd"
                archive.addfile(item)
            item = tarfile.TarInfo("./out/fine")
            item.size = 2
            archive.addfile(item, io.BytesIO(b"ok"))
        self.assertEqual(bundle.unpack(stream.getvalue()), {"out/fine": b"ok"})

    def test_a_file_with_holes_is_no_ordinary_file(self):
        """Its head can claim any size without sending it."""
        item = tarfile.TarInfo("out/stdout")
        item.type = tarfile.GNUTYPE_SPARSE
        head = bytearray(item.tobuf(tarfile.GNU_FORMAT))
        head[483:495] = b"00100000000\0"  # 16 MiB
        head[148:156] = b" " * 8
        head[148:156] = b"%06o\0 " % sum(head)
        self.assertEqual(bundle.unpack(bytes(head) + b"\0" * 1024), {})

    def test_what_is_no_archive(self):
        whole = bundle.pack({"a": b"x" * 5000})
        for data in (b"", b"hello", whole[:3000], b"\0" * 100, whole.replace(b"ustar", b"USTAR")):
            with self.subTest(data[:8]):
                try:
                    self.assertEqual(bundle.unpack(data), {})
                except bundle.Broken:
                    pass
        with self.assertRaises(bundle.Broken):
            bundle.unpack(whole[:3000])
        with self.assertRaisesRegex(bundle.Broken, "too many files"):
            bundle.unpack(bundle.pack({str(n): b"" for n in range(bundle.MOST + 1)}))


class JudgingTests(unittest.TestCase):
    def found(self, out: str = "", err: str = "", code: int = 0, **files: str) -> Attempt:
        return Attempt("", code, out, err, files)

    def test_every_expectation(self):
        good = self.found("wrote 3 rows\nto  a file", "a warning", done="finished")
        for expect in (Expected(), Expected(output=("wrote 3 rows to a", "warning")), Expected(absent=("error",)), Expected(files={"done": ("finished",)}), Expected(files={"done": ()})):
            self.assertEqual(unmet(expect, "", good), [])
        for expect, told in ((Expected(code=2), "the exit code is 0 and not 2"), (Expected(output=("4 rows",)), "the output has no “4 rows”"), (Expected(absent=("warning",)), "the output has “warning”"),
                             (Expected(files={"other": ()}), "there is no file other"), (Expected(files={"done": ("begun",)}), "the file done has no “begun”")):
            self.assertEqual(unmet(expect, "", good), [told])

    def test_the_output_of_the_page(self):
        real = self.found("one\n  two   2\nthree\nfour\n")
        for page in ("one\ntwo 2\nthree\nfour", "one\n...\nfour", "two 2\n\n…\n", ""):
            self.assertEqual(unmet(Expected(), page, real), [])
        for page, line in (("one\ntwo 3", "two 3"), ("two 2\none", "one"), ("one\none", "one"), ("tw", "tw")):
            self.assertEqual(unmet(Expected(), page, real), [f"the page shows “{line}”, which the output does not have there"])

    def test_a_check_that_notices_nothing_proves_nothing(self):
        good, bad = self.found("x"), self.found("no such option", code=2)
        self.assertEqual(verdict(good, [], {"typo": (bad, ["the exit code is 2 and not 0"], ("no such option",))}).outcome, "passed")
        self.assertEqual(verdict(bad, ["the exit code is 2 and not 0"], {}).outcome, "failed")
        for controls, told in (({"typo": (good, [], ())}, "The mistake typo was not noticed"), ({"typo": (bad, ["x"], ("unknown format",))}, "failed for another reason"), ({"typo": (Attempt("it did not end within 60 s"), [], ())}, "The control typo says nothing")):
            found = verdict(good, [], controls)
            self.assertEqual(found.outcome, "error")
            self.assertIn(told, found.reason)
        self.assertEqual(verdict(Attempt("the storage was full"), [], {}).outcome, "error")

    def test_what_came_back(self):
        whole = {"facts": b"end yes\n", "code": b"3\n", "stdout": b"a\r\nb\xff", "stderr": b"", "files/x/y.txt": b"z"}
        found = attempt(Done(0, packed(whole), b""), rule(), Decimal(1))
        self.assertEqual((found.broken, found.code, found.out, dict(found.files)), ("", 3, "a\nb�", {"x/y.txt": "z"}))
        for done, told in ((Done(None, b"", b"", missing="FileNotFoundError"), "could not be started"), (Done(None, b"", b"", stopped="time"), "did not end within 60 s"), (Done(None, b"", b"", stopped="size"), "more than 256 KiB"),
                           (Done(125, b"", b"docker: no such image\n"), "exit code 125: docker: no such image"), (Done(97, packed(whole), b""), "broke off with exit code 97"), (Done(0, packed({k: v for k, v in whole.items() if k != "facts"}), b""), "broke off"),
                           (Done(0, packed({k: v for k, v in whole.items() if k != "code"}), b""), "exit code did not come back"), (Done(0, packed({**whole, "code": b"0; rm"}), b""), "exit code did not come back"), (Done(0, b"junk", b""), "no archive")):
            with self.subTest(told):
                self.assertIn(told, attempt(done, rule(), Decimal(1)).broken)

    def test_what_a_reader_types(self):
        self.assertEqual(session("$ tool a \\\n    --b\nwrote 3\n$ tool c", "sh"), ("tool a \\\n    --b\ntool c\n", "wrote 3"))
        self.assertEqual(session("# first\ntool a\n", "bash"), ("# first\ntool a\n", ""))
        self.assertEqual(session("# tool a\n\nwrote 3", "console"), ("tool a\n", "\nwrote 3"))
        self.assertEqual(session("$x = 3", "php"), ("$x = 3", ""))
        self.assertEqual(session("> quoted\nand not", "markdown"), ("> quoted\nand not", ""))

    def test_a_long_output_is_cut_in_the_record(self):
        row = kept(self.found("x" * 20_000, "short"))
        self.assertEqual((row["out"][:16_001], row["err"]), ("x" * 16_000 + "\n", "short"))
        self.assertIn("[4000 more characters]", row["out"])


class Played(Place):
    """No isolation at all. It plays what a container would send back, and nothing is executed."""

    def __init__(self, *args, answers=None, facts=None, stays=()):
        super().__init__(*args)
        self.answers, self.facts, self.stays = answers or (lambda files, command: (0, "name,rows\ndata.csv,3\n", "", {"done.txt": "finished 3"})), facts or held(), stays
        self.runs, self.cleaned, self.late, self.old, self.fails = [], [], [], [], None
        self.about = {"kind": "docker", "image": "played", "image_id": "sha256:0"}

    def problems(self, facts):
        return Docker.problems(self, facts)
    given = ()

    def run(self, files, command, name):
        self.runs.append((dict(files), tuple(command), name))
        if isinstance(self.fails, Exception):
            raise self.fails
        if self.fails:
            return self.fails
        text = "".join(f"{k} {v}\n" for k, v in (self.facts if isinstance(self.facts, Facts) else self.facts(len(self.runs))).rows).encode()
        if not command:
            return Done(0, packed({"facts": text}), b"")
        code, out, err, made = self.answers(files, command)
        return Done(0, packed({"facts": text, "code": f"{code}\n".encode(), "stdout": out.encode(), "stderr": err.encode(), **{f"files/{k}": v.encode() for k, v in made.items()}}), b"")

    def clean(self, name, *, late=False):
        self.cleaned.append(name)
        self.late.append(late)
        return f"the container {name} is still there" if name in self.stays or len(self.cleaned) in self.stays else ""

    def leftovers(self):
        return self.old


SECOND = """
[[execution]]
name = "second"
isolation = "bwrap"
program = PROGRAM
examples = ["rows"]
sources = ["docs"]
until = "2099-12-31T00:00:00Z"
"""


def strict(files, command):
    """Behaves as the product of these tests."""
    sample = files["in/example.sh"].decode()
    if "cvs" in sample:
        return 2, "", "argument --as: invalid choice: 'cvs'", {}
    if "in/data.csv" not in files:
        return 1, "", "FileNotFoundError: data.csv", {}
    return 0, "name,rows\ndata.csv,3\n", "", {"done.txt": "finished 3"}


class ExecutingCase(ProjectCase):
    def setUp(self):
        super().setUp()
        self.write("docs/export.md", PAGE)
        self.write("product/rows.py", ROWS)
        self.write("product/data.csv", "a\nb\nc\n")
        self.define(EXAMPLE)
        self.elsewhere = self.base.parent / f"{self.base.name}-away"
        self.elsewhere.mkdir()
        self.addCleanup(shutil.rmtree, self.elsewhere, ignore_errors=True)
        self.permit()
        self.cli("init", self.config)
        self.cli("snapshot", self.config)

    def define(self, *examples: str) -> None:
        self.configure(source_toml("docs"), source_toml("product", role="behavior"), *examples)

    def permit(self, text: str = "", *, isolation: str = "docker", program: str | None = None, image: str = "python:3.12-slim", examples: str = '["rows"]', sources: str = '["docs", "product"]', until: str = "2099-12-31T00:00:00Z") -> Path:
        path = self.elsewhere / "allowed.toml"
        path.write_text(f'schema = 1\nproject = "sample-help"\n[[execution]]\nname = "local"\nisolation = "{isolation}"\nprogram = {json.dumps(program or str(self.elsewhere / "docker"))}\n'
                        + (f'image = "{image}"\n' if isolation == "docker" else "") + f'examples = {examples}\nsources = {sources}\nuntil = "{until}"\n{text}', encoding="utf-8")
        return path

    def execute(self, *args, code: int = 0, played: Played | None = None, **more) -> dict:
        self.played = played
        made = {"place_for": lambda allowed, workspace: self.made(allowed, workspace, more)} if played is None else {"place_for": lambda *_: played}
        with patch.multiple(executing, **made):
            words = ("example", "run", self.config, "--permissions", self.elsewhere / "allowed.toml", *args)
            if code in (2, 130):
                self.cli(*words, code=code)
                return {}
            return self.result(*words, code=code)

    def made(self, allowed, workspace, more):
        self.played = Played(allowed, workspace, **{"answers": strict, **more})
        return self.played


class ExecutingTests(ExecutingCase):
    """The way from the page to the record, with a place that is only played."""

    def test_an_example_and_its_mistakes(self):
        found = self.execute()
        row, = found["examples"]
        self.assertEqual((row["outcome"], found["places"], found["left_behind"], [x["id"] for x in row["attempts"]]), ("passed", 4, 0, ["as written", "wrong-format", "no-data"]))
        self.assertEqual([name for *_, name in self.played.runs], self.played.cleaned)
        self.assertEqual(len(set(self.played.cleaned)), 4)
        files = self.played.runs[1][0]
        self.assertEqual((sorted(files), files["in/example.sh"], files["keep"]), (["in/data.csv", "in/example.sh", "in/rows.py", "keep"], b"python rows.py data.csv --as csv\n", b"done.txt\n"))
        self.assertEqual(self.played.runs[0][1], ())  # First it only looks around.
        self.assertFalse(self.played.folder.exists())
        self.assertIn("passed", self.cli("example", "list", self.config))

    def test_the_record_tells_everything(self):
        found, = self.execute()["examples"]
        with Store.open(load_project(self.config).state, readonly=True) as store:
            receipt = store.get(found["receipt"])
            told = json.loads(store.blobs.get(receipt.artifact))
        self.assertEqual((receipt.name, receipt.method, receipt.outcome, receipt.environment), ("example.rows", "example-run", "passed", "docker, sha256:0"))
        self.assertEqual((told["digest"], told["run"], told["page"], told["place"]), (found["digest"], ["sh", "example.sh"], {"source": "docs", "path": "export.md", "line": 6}, "local"))
        self.assertEqual([(x["id"], x["code"], bool(x["unmet"])) for x in told["attempts"]], [("as written", 0, False), ("wrong-format", 2, True), ("no-data", 1, True)])
        self.assertEqual((told["isolation"]["limits"]["seconds"], ["link", "lo"] in told["isolation"]["seen"], len(told["files"])), (60, True, 3))
        self.assertNotIn(str(self.base), json.dumps(told))

    def test_the_results_as_recorded_runs(self):
        target = self.elsewhere / "receipts" / "examples.json"
        self.execute("--receipts", target)
        data, = json.loads(target.read_text(encoding="utf-8"))["receipts"]
        self.assertEqual((data["name"], data["method"], data["outcome"]), ("example.rows", "example-run", "passed"))
        self.assertIn("sha256:0", data["environment"])

    def test_a_result_can_be_evidence(self):
        self.define(source_toml("results", role="measurement"), EXAMPLE)
        self.write("results/.keep", "")
        target = self.elsewhere / "examples.json"
        self.execute("--receipts", target)
        shutil.copy(target, self.base / "results" / "examples.json")
        self.cli("snapshot", self.config)
        self.cli("extract", self.config)
        claim = next(x["claim"] for x in self.result("statements", self.config)["statements"] if "Write the rows" in x["text"])
        self.cli("review", "link", self.config, claim, "--source", "results", "--path", "examples.json", "--run", "example.rows", "--question", "measurement", "--reason", "The example shows it", "--actor", "sam")

    def test_a_receipt_never_goes_into_a_source(self):
        self.execute("--receipts", self.base / "product" / "examples.json", code=2)
        self.assertIn("overlaps with the source product", self.stderr)
        self.assertEqual(self.played, None)

    def test_a_page_that_is_wrong(self):
        self.write("docs/export.md", PAGE.replace("data.csv,3", "data.csv,4"))
        self.cli("snapshot", self.config)
        found = self.execute(code=1)
        self.assertEqual((found["examples"][0]["outcome"], found["places"]), ("failed", 2))  # A mistake more would tell nothing.
        self.assertIn("the page shows “data.csv,4”", found["examples"][0]["reason"])

    def test_a_check_that_cannot_fail(self):
        found = self.execute(code=3, answers=lambda files, command: (0, "name,rows\ndata.csv,3\n", "", {"done.txt": "finished 3"}))
        self.assertEqual(found["examples"][0]["outcome"], "error")
        self.assertIn("the expectation proves nothing", found["examples"][0]["reason"])

    def test_nothing_runs_in_a_place_with_a_hole(self):
        self.execute(code=2, facts=held(link="eth0"))
        self.assertIn("local does not isolate: it has a network. Nothing was executed", self.stderr)
        self.assertEqual((len(self.played.runs), len(self.played.cleaned)), (1, 1))
        self.assertEqual(self.result("example", "list", self.config)["examples"][0]["last"], None)

    def test_a_place_that_does_not_even_start(self):
        played = Played(rule(), "w")
        for fails, told in ((Done(125, b"", b"no space left\n"), "does not isolate: what came back is no archive, exit code 125: no space left"), (Conflict("the program is gone"), "the program is gone")):
            played.fails = fails
            self.execute(played=played, code=2)
            self.assertIn(told, self.stderr)
        self.assertEqual((len(played.runs), len(played.cleaned)), (2, 2))

    def test_the_folder_of_the_place_is_gone_too(self):
        with patch.object(Place, "__exit__", lambda *_: None):
            self.execute(code=2)
        self.assertIn("could not be removed", self.stderr)
        shutil.rmtree(self.played.folder)

    def work(self) -> list[str]:
        with Store.open(load_project(self.config).state, readonly=True) as store:
            return [x.status for x in store.runs("example")]

    def test_the_work_is_recorded_from_its_start_to_its_end(self):
        real, renewed = RunHandle.advance, []
        with patch.object(RunHandle, "advance", lambda this, *a, **k: (renewed.append(a), real(this, *a, **k))[1]):
            self.execute()
        self.assertEqual((self.work(), len(renewed)), (["completed"], 4))  # Once before every place, so that nobody else takes the workspace.
        self.execute(code=2, stays=(1,))
        self.assertEqual(self.work(), ["completed", "running"])
        self.assertEqual(self.result("resume", self.config), {"resumed": None})
        self.execute()
        self.assertEqual(self.work(), ["completed", "completed"])

    def test_a_place_that_opens_later_says_nothing(self):
        found = self.execute(code=3, facts=lambda number: held() if number < 2 else held(user="0"))
        self.assertIn("the place did not hold, it runs with the rights of an administrator", found["examples"][0]["reason"])

    def test_what_stays_behind_ends_everything(self):
        self.execute(code=2, stays=(2,))
        self.assertIn("is still there. Remove it before you go on", self.stderr)
        self.assertEqual(len(self.played.runs), 2)

    def test_what_a_broken_run_left_behind_is_removed_first(self):
        played = Played(rule(), "w", answers=strict)
        played.old = ["kazproof-0123456789abcdef"]
        self.assertEqual(self.execute(played=played)["removed"], played.old)
        self.assertEqual(played.cleaned[0], played.old[0])
        played = Played(rule(), "w", answers=strict, stays=(1,))
        played.old = ["kazproof-0123456789abcdef"]
        self.execute(played=played, code=2)
        self.assertEqual(played.runs, [])

    def test_a_run_that_took_too_long_is_looked_for_twice(self):
        """The program that asked for the place was stopped, and nobody knows how far it was."""
        for done, late in ((Done(-1, b"", b"", stopped="time"), True), (Done(-1, b"", b"", stopped="size"), True), (Done(3, b"", b"broken"), False)):
            with self.subTest(done=done):
                played = Played(rule(), "w")
                played.fails = done
                self.execute(played=played, code=2)
                self.assertIn("Nothing was executed", self.stderr)
                self.assertEqual(set(played.late), {late})

    def test_an_interrupt_leaves_nothing(self):
        waiting, seen = threading.Event(), threading.Event()

        def slow(files, command):
            seen.set()
            waiting.wait(20)
            return strict(files, command)
        played = Played(rule(), "w", answers=slow)
        played.stop = waiting.set
        with patch.object(executing, "cancelled", seen.is_set):
            self.execute(played=played, code=130)
        self.assertEqual([name for *_, name in played.runs], played.cleaned)
        self.assertTrue(played.late[-1])  # Its place could still have been in the making.
        self.assertIn("nothing is left behind", self.stderr)
        self.assertTrue(waiting.is_set())
        self.assertEqual(self.work(), ["cancelled"])
        self.assertEqual(self.result("resume", self.config), {"resumed": None})
        self.assertFalse(played.folder.exists())

    def test_the_project_cannot_allow_anything(self):
        self.cli("example", "run", self.config, code=2)
        self.assertIn("no example is executed without a permission", self.stderr)
        for change, told in ((dict(examples='["other"]'), "does not allow the example rows"), (dict(sources='["docs"]'), "needs files of product, which local does not allow"), (dict(until="2020-01-01T00:00:00Z"), "ended on 2019-12-31"),
                             (dict(text=f'reviewed = ["{"0" * 64}"]\n'), "is not what somebody reviewed"), (dict(program=str(self.base / "docker")), "the program that isolates must lie on a drive of this computer, outside of the project"), (dict(program="docker"), "expected the whole path")):
            with self.subTest(told):
                self.permit(**change)
                self.execute("rows", code=2)
                self.assertIn(told, self.stderr)
                self.assertIsNone(self.played)
        self.permit()
        self.execute("missing", code=2)
        self.assertIn("there is no example missing", self.stderr)

    def test_one_of_several_places(self):
        second = SECOND.replace("PROGRAM", json.dumps(str(self.elsewhere / "bwrap")))
        self.permit(second)
        self.execute(code=2)
        self.assertIn("name one of local, second", self.stderr)
        self.execute("--place", "local")
        self.execute("--place", "second", code=2)
        self.assertIn("which second does not allow", self.stderr)
        self.execute("--place", "third", code=2)
        self.assertIn("allows no execution in third", self.stderr)
        self.permit(second.replace('"second"', '"local"'))
        self.cli("doctor", self.config, "--permissions", self.elsewhere / "allowed.toml", code=2)
        self.assertIn("repeats the name local", self.stderr)

    def test_a_review_holds_until_something_changes(self):
        shown = self.result("example", "show", self.config, "rows", "--permissions", self.elsewhere / "allowed.toml")
        self.assertEqual((shown["permitted"], shown["sample"], shown["printed"]), (True, "python rows.py data.csv --as csv", "name,rows\ndata.csv,3"))
        self.permit(f'reviewed = ["{shown["digest"]}"]\n')
        self.execute()
        for path, before, after in (("docs/export.md", "python rows.py", "python3 rows.py"), ("product/rows.py", "finished", "ended"), ("product/data.csv", "a", "z")):
            with self.subTest(path):
                kept = (self.base / path).read_text(encoding="utf-8")
                self.write(path, kept.replace(before, after))
                self.cli("snapshot", self.config)
                self.execute(code=2)
                self.assertIn("is not what somebody reviewed", self.stderr)
                self.assertFalse(self.result("example", "show", self.config, "rows", "--permissions", self.elsewhere / "allowed.toml")["permitted"])
                self.assertFalse(self.result("example", "list", self.config)["examples"][0]["last"]["current"])
                self.write(path, kept)
                self.cli("snapshot", self.config)
        self.assertEqual(self.execute()["examples"][0]["digest"], shown["digest"])

    def test_the_workspace_stays_reserved_for_the_longest_run(self):
        self.assertLess(timedelta(seconds=480 + place.STARTING + executing.ENDING + place.GONE + 2 * place.PATIENCE), LEASE)
        self.permit("seconds = 481\n")
        self.cli("doctor", self.config, "--permissions", self.elsewhere / "allowed.toml", code=2)
        self.assertIn("seconds", self.stderr)

    def test_the_digest_covers_the_definition(self):
        def told() -> str:
            return self.result("example", "show", self.config, "rows")["digest"]
        before = told()
        for old, new in (('run = ["sh", ', 'run = ["bash", '), ('"finished 3"', '"finished"'), ('shown = "name,rows"', 'shown = "data.csv,3"'), ('by = "csv --as cvs"', 'by = "csv --as xml"'), ('because = ["invalid choice"]', 'because = ["invalid"]')):
            with self.subTest(new):
                self.define(EXAMPLE.replace(old, new))
                self.assertNotEqual(told(), before)
        self.define(EXAMPLE)
        self.assertEqual(told(), before)
        self.write("docs/export.md", PAGE.replace("data.csv,3", "data.csv,5"))
        self.cli("snapshot", self.config)
        self.assertNotEqual(told(), before)

    def test_where_the_files_go(self):
        self.write("product/lib/a/one.py", "1\n")
        self.write("product/library/two.py", "2\n")
        self.define(EXAMPLE.replace('{ source = "product", path = "." }', '{ source = "product", path = "lib", to = "src" }, { source = "product", path = "library/two.py", to = "second.py" }, { source = "product", path = "data.csv" }, { source = "docs", path = "export.md" }'))
        self.cli("snapshot", self.config)
        shown = self.result("example", "show", self.config, "rows")
        self.assertEqual([x["path"] for x in shown["files"]], ["data.csv", "example.sh", "export.md", "second.py", "src/a/one.py"])

    def test_files_that_nobody_read_are_not_left_out_in_silence(self):
        self.configure(source_toml("docs"), source_toml("product", role="behavior", extra="max_file_bytes = 100\n"), EXAMPLE)
        self.cli("snapshot", self.config, code=3)
        self.execute("rows", code=2)
        self.assertRegex(self.stderr, "rows.py (cannot be|was not) read")
        self.assertIsNone(self.played)
        self.configure(source_toml("docs"), source_toml("product", role="behavior", extra="max_file_bytes = 100\n"), EXAMPLE.replace('path = "." }', 'path = "rows.py" }').replace('"data.csv" }', '"rows.py" }'))
        self.execute("rows", code=2)
        self.assertIn("product/rows.py cannot be read: ", self.stderr)

    def test_a_folder_that_was_not_listed_whole(self):
        def given(path: str, *gaps: str) -> dict:
            view = SimpleNamespace(entries={"lib/deep/a.py": SimpleNamespace(blob="x"), "library.py": SimpleNamespace(blob="x")}, manifest=SimpleNamespace(gaps=[SimpleNamespace(subject=x, reason="no right") for x in gaps]), data=lambda name: b"")
            return examples._given(SimpleNamespace(id="rows"), view, "product", path, "", {})
        for path, gap in (("", "*"), ("", "other/"), ("lib", "*"), ("lib", "lib/"), ("lib", "lib/private/"), ("lib", "lib/b.py"), ("lib/deep", "lib/")):
            with self.subTest(path=path, gap=gap), self.assertRaisesRegex(Conflict, "nobody knows whether something is missing"):
                given(path, gap)
        for path, gap in (("lib", "other/"), ("lib", "library.py"), ("library.py", "*"), ("lib", "lib"), ("lib/deep", "lib/d")):
            with self.subTest(path=path, gap=gap):
                self.assertEqual(len(given(path, gap)), 1)

    def test_a_limit_for_all_files(self):
        for name, limit in (("MOST", 2), ("LARGEST", 200)):
            with patch.object(examples, name, limit):
                self.execute(code=2)
            self.assertIn("rows gets more than", self.stderr)

    def test_only_what_was_captured_is_executed(self):
        self.write("product/rows.py", "raise SystemExit('changed after the capture')\n")
        self.execute()
        self.assertIn(b"finished", self.played.runs[1][0]["in/rows.py"])

    def test_definitions_that_make_no_sense(self):
        for before, after, told in (('block = "rows.py"', 'block = "nothing"', "no sample has the words “nothing”"), ('block = "rows.py"', 'block = "csv"', "2 samples have the words"), ('replace = "csv --as csv"', 'replace = "tsv"', "occur 0 times in the sample"),
                                    ('replace = "csv --as csv"', 'replace = "csv"', "occur 2 times"), ('without = "data.csv"', 'without = "other.csv"', "which is no given file"), ('path = "."', 'path = "lib"', "product holds no lib"),
                                    ('file = "example.sh"', 'file = "data.csv"', "a given file and the sample at once"), ('file = "example.sh"', 'file = "data.csv/example.sh"', "data.csv is a file and a folder at once"),
                                    ('path = "." }', 'path = ".", to = "x" }, { source = "product", path = "data.csv", to = "x/rows.py" }', "two given files want to be x/rows.py"), ('without = "data.csv"', 'without = "example.sh"', "which is no given file"),
                                    ('shown = "name,rows"', 'shown = "rows.py data.csv"', "shows no output"), ('path = "export.md"', 'path = "import.md"', "cannot be read: there is no such page")):
            with self.subTest(told):
                self.define(EXAMPLE.replace(before, after))
                self.execute("rows", code=2)
                self.assertIn(told, self.stderr)
                self.assertIsNotNone(self.result("example", "list", self.config)["examples"][0]["problem"])

    def test_definitions_that_are_refused(self):
        self.permit()
        for before, after in (('file = "example.sh"', 'file = "../example.sh"'), ('file = "example.sh"', 'file = "/example.sh"'), ('file = "example.sh"', 'file = "-x"'), ('run = ["sh", "example.sh"]', "run = []"), ('run = ["sh", "example.sh"]', 'run = "sh example.sh"'),
                              ('source = "docs"\n', 'source = "blog"\n'), ('{ source = "product", path = "." }', '{ source = "blog", path = "." }'), ('{ source = "product", path = "." }', '{ source = "product", path = "../x" }'),
                              ('by = "csv --as cvs", ', ""), ('by = "csv --as cvs"', 'by = "csv --as csv"'), ('without = "data.csv"', 'without = "data.csv", replace = "a", by = "b"'), ('{ shown = "name,rows", files = { "done.txt" = ["finished 3"] } }', "{ }"),
                              ('"done.txt" =', '"../done.txt" ='), ('shown = "name,rows"', 'code = 300'), ('shown = "name,rows"', 'code = true'), ('id = "no-data"', 'id = "wrong-format"')):
            with self.subTest(after):
                self.define(EXAMPLE.replace(before, after, 1))
                self.assertNotEqual(EXAMPLE, EXAMPLE.replace(before, after, 1))
                self.cli("doctor", self.config, code=2)
        for before, after in (('run = ["sh", "example.sh"]', 'run = ["-c", "example.sh"]'), ('run = ["sh", "example.sh"]', 'run = ["sh", "a\\nb"]')):
            self.define(EXAMPLE.replace(before, after))
            self.cli("doctor", self.config, code=2)
        self.define(EXAMPLE[:EXAMPLE.index("controls")] + "controls = []\n")
        self.cli("doctor", self.config, code=2)
        self.assertIn("at least one mistake that has to be noticed", self.stderr)

    def test_permissions_that_are_refused(self):
        self.permit()
        good = (self.elsewhere / "allowed.toml").read_text(encoding="utf-8")
        shown = json.loads(self.cli("doctor", self.config, "--permissions", self.elsewhere / "allowed.toml", "--json"))
        self.assertIn('"seconds": 60', json.dumps(shown))
        for before, after in (("[[execution]]", "[[execution]]\nnetwork = true"), ('isolation = "docker"', 'isolation = "none"'), ('image = "python:3.12-slim"\n', ""), ('image = "python:3.12-slim"', 'image = "--privileged"'), ('image = "python:3.12-slim"', 'image = "a b"'),
                              ("until =", "disk = 600\nuntil ="), ("until =", "seconds = 0\nuntil ="), ("until =", 'reviewed = ["abc"]\nuntil ='), ('examples = ["rows"]', "examples = []")):
            with self.subTest(after):
                (self.elsewhere / "allowed.toml").write_text(good.replace(before, after), encoding="utf-8")
                self.cli("doctor", self.config, "--permissions", self.elsewhere / "allowed.toml", code=2)


if __name__ == "__main__":
    unittest.main()
