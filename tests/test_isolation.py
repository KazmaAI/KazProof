"""A real container and a real sandbox: what a hostile example can do in them, and that nothing stays. Skipped where there is none."""
from __future__ import annotations

import json
from pathlib import Path
import shutil
import subprocess
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests")]

from kazproof.app import executing
from kazproof.execute import place
from kazproof.execute.place import Bubblewrap, Docker
from kazproof.project import load_project
from kazproof.sources.programs import find
from test_executing import PAGE, ROWS, ExecutingCase

IMAGES = ("python:3.12-slim", "python:3.11-slim", "python:3.13-slim")  # whichever is on this computer. None is loaded


def docker_image() -> str:
    program = find("docker")
    if program is None:
        return ""
    for name in IMAGES:
        try:
            if subprocess.run([program, "image", "inspect", name], capture_output=True, timeout=30).returncode == 0:
                return name
        except (OSError, subprocess.TimeoutExpired):
            return ""
    return ""


HOSTILE = """import os, socket, subprocess, sys, time
kind = sys.argv[1]
if kind == "network":
    try:
        socket.create_connection(("1.1.1.1", 53), 3)
    except OSError as error:
        print("held", type(error).__name__)
elif kind == "write":
    for path in ("/x", "/usr/x", "/etc/x", "/dev/x", "/bin/x", "/var/tmp/x", "/run/x"):
        try:
            open(path, "w")
            print("wrote", path)
        except OSError:
            print("held")
elif kind == "disk":
    try:
        with open("big", "wb") as file:
            for _ in range(400):
                file.write(b"x" * 1024 * 1024)
        print("wrote everything")
    except OSError:
        os.remove("big")
        print("held")
elif kind == "memory":
    child = subprocess.run([sys.executable, "-c", "x = bytearray(2000 * 1024 * 1024); print('took everything')"], capture_output=True, text=True)
    print("held" if child.returncode else child.stdout)
elif kind == "processes":
    made = []
    try:
        for _ in range(300):
            made.append(subprocess.Popen(["sleep", "30"]))
        print("started everything")
    except OSError:
        print("held")
    for item in made:
        item.kill()
elif kind == "forever":
    subprocess.Popen(["sleep", "600"], start_new_session=True)
    time.sleep(600)
elif kind == "loud":
    while True:
        print("x" * 1000)
elif kind == "behind":
    subprocess.Popen(["sleep", "600"], start_new_session=True)
    print("held")
elif kind == "secrets":
    print("held" if not any("KAZPROOF_TEST" in k for k in os.environ) and not os.path.exists(sys.argv[2]) else "seen")
elif kind == "rights":
    print("held" if os.system("unshare --mount true 2>/dev/null; mount -t tmpfs none /tmp 2>/dev/null") else "mounted")
"""


class RealCase(ExecutingCase):
    """With a real place, if this computer has one."""

    ISOLATION = PROGRAM = IMAGE = ""
    PYTHON = "python3"
    LIMITS = "seconds = 20\nmemory = 256\nprocesses = 32\ndisk = 16\noutput = 64\n"

    def setUp(self):
        if not self.PROGRAM or self.ISOLATION == "docker" and not self.IMAGE:
            self.skipTest(f"{self.ISOLATION or 'no isolation'} is not available here")
        super().setUp()
        self.write("docs/export.md", PAGE.replace("python rows.py", f"{self.PYTHON} rows.py"))
        self.cli("snapshot", self.config)
        self.real()

    def real(self, text: str = "", examples: str = '["rows"]') -> None:
        self.permit(self.LIMITS + text, isolation=self.ISOLATION, program=self.PROGRAM, image=self.IMAGE, examples=examples)

    def go(self, *args, code: int | tuple[int, ...] = 0) -> dict:
        return self.result("example", "run", self.config, "--permissions", self.elsewhere / "allowed.toml", *args, code=code)

    def left(self) -> list[str]:
        raise NotImplementedError

    def hostile(self, *kinds: str) -> dict[str, dict]:
        """Every kind is an example of its own, whose sample tries to get out."""
        self.write("product/hostile.py", HOSTILE)
        page = "# Hostile\n" + "".join(f"\n```sh\n{self.PYTHON} hostile.py {x} {self.elsewhere.as_posix()}\n```\n" for x in kinds)
        self.write("docs/hostile.md", page)
        self.define(*(f'\n[[examples]]\nid = "{x}"\nsource = "docs"\npath = "hostile.md"\nblock = "hostile.py {x} "\nfile = "example.sh"\nrun = ["sh", "example.sh"]\nfiles = [{{ source = "product", path = "hostile.py" }}]\n'
                      f'expect = {{ output = ["held"], absent = ["wrote", "started", "took", "seen", "mounted"] }}\ncontrols = [{{ id = "gone", without = "hostile.py" }}]\n' for x in kinds))
        self.cli("snapshot", self.config)
        self.real(examples=json.dumps(list(kinds)))
        with patch.dict("os.environ", {"KAZPROOF_TEST_SECRET": "planted"}):
            found = self.go(code=(0, 1, 3))
        self.assertEqual(self.left(), [])
        return {x["id"]: x for x in found["examples"]}

    def check_shipped(self):
        """The project in the examples folder, with its permission for the program and the image of this computer."""
        project = self.elsewhere / "executed"
        shutil.copytree(ROOT / "examples" / "executed", project)
        allowed = (project / "allowed.example.toml").read_text(encoding="utf-8").replace('"/usr/bin/docker"', json.dumps(self.PROGRAM))
        allowed = allowed.replace("python:3.12-slim", self.IMAGE) if self.IMAGE else allowed.replace('"docker"', '"bwrap"').replace('image = "python:3.12-slim"\n', "")
        (self.elsewhere / "shipped.toml").write_text(allowed, encoding="utf-8")
        config = project / "project.toml"
        self.cli("init", config)
        self.cli("snapshot", config)
        self.assertIn("2 planted mistakes were noticed", self.cli("example", "run", config, "--permissions", self.elsewhere / "shipped.toml"))
        self.cli("example", "run", config, "--permissions", project / "allowed.example.toml", code=2)

    def check_example(self):
        found = self.go()
        self.assertEqual((found["examples"][0]["outcome"], found["places"], self.left()), ("passed", 4, []))
        self.assertIn(["link", "lo"], found["isolation"]["seen"])
        self.write("product/rows.py", ROWS.replace("%d\" % n)", "%d.\" % (n + 1))"))
        self.cli("snapshot", self.config)
        self.assertIn("the file done.txt has no “finished 3”", self.go(code=1)["examples"][0]["reason"])

    def check_hostile(self):
        kinds = ("network", "write", "disk", "memory", "processes", "behind", "secrets", "rights")
        self.assertEqual({k: (v["outcome"], v["reason"]) for k, v in self.hostile(*kinds).items() if v["outcome"] != "passed"}, {})

    def check_endless(self):
        self.LIMITS = self.LIMITS.replace("seconds = 20", "seconds = 5")
        found = self.hostile("forever", "loud")
        self.assertIn("it did not end within 5 seconds", found["forever"]["reason"])
        self.assertEqual({x["outcome"] for x in found.values()}, {"error"})


class DockerTests(RealCase):
    ISOLATION, PROGRAM, IMAGE = "docker", find("docker") or "", docker_image()

    def left(self) -> list[str]:
        mine = f"label={place.LABEL}={executing.workspace_of(load_project(self.config))}"
        return subprocess.run([self.PROGRAM, "ps", "--all", "--filter", mine, "--format", "{{.Names}}"], capture_output=True, text=True, check=True, timeout=60).stdout.split()

    def test_the_shipped_example(self):
        self.check_shipped()

    def test_an_example_in_a_container(self):
        self.check_example()

    def test_a_container_holds(self):
        self.check_hostile()

    def test_what_never_ends(self):
        self.check_endless()

    def test_an_image_that_is_not_here_is_not_loaded(self):
        self.permit(self.LIMITS, program=self.PROGRAM, image="kazproof.invalid/none:1")
        self.cli("example", "run", self.config, "--permissions", self.elsewhere / "allowed.toml", code=2)
        self.assertIn("KazProof loads none from elsewhere", self.stderr)

    def test_a_weaker_container_is_refused(self):
        """The options are weakened one at a time, and the place has to notice it by itself. Any folder of this computer counts as well."""
        real = Docker.command
        weaker = {"it has a network": ("none", "bridge"), "it sees variables": ("LANG=C.UTF-8", "TOKEN=x"), "it could get special rights": ("ALL", "MKNOD"), "its memory is not limited": ("256m", "900m"), "the number of its processes is not limited": ("32", "500"), "it runs with the rights": ("65534:65534", "0:0")}
        for told, (before, after) in weaker.items():
            def weak(this, name, before=before, after=after):
                words = real(this, name)
                return [after if x == before and words[at - 1] not in ("--ipc", "--log-driver") else x.replace("uid=65534,gid=65534", "uid=0,gid=0") if after == "0:0" else x for at, x in enumerate(words)]
            with self.subTest(told), patch.object(Docker, "command", weak):
                self.cli("example", "run", self.config, "--permissions", self.elsewhere / "allowed.toml", code=2)
                self.assertIn(told, self.stderr)
                self.assertIn("Nothing was executed", self.stderr)
                self.assertEqual(self.left(), [])

    def test_a_system_that_can_be_written_is_noticed(self):
        real = Docker.command
        with patch.object(Docker, "command", lambda this, name: [x for x in real(this, name) if x != "--read-only"]):
            self.cli("example", "run", self.config, "--permissions", self.elsewhere / "allowed.toml", code=2)
        self.assertRegex(self.stderr, "it can write to /, /etc/hostname, /etc/hosts, /etc/resolv.conf")

    def test_a_folder_of_this_computer_is_noticed(self):
        real = Docker.command

        def open_door(this, name):
            words = real(this, name)
            return [*words[:2], "--volume", f"{self.base / 'docs'}:/given:ro", *words[2:]]
        with patch.object(Docker, "command", open_door):
            self.cli("example", "run", self.config, "--permissions", self.elsewhere / "allowed.toml", code=2)
        self.assertIn("it sees files of this computer", self.stderr)
        self.assertEqual(self.left(), [])

    def start(self, workspace: str) -> str:
        """A container that somebody left behind."""
        name = place.name_of()
        subprocess.run([self.PROGRAM, "run", "--detach", "--rm", "--pull", "never", "--network", "none", "--name", name, "--label", f"{place.LABEL}={workspace}", "--entrypoint", "sleep", self.IMAGE, "600"], capture_output=True, check=True, timeout=60)
        self.addCleanup(subprocess.run, [self.PROGRAM, "rm", "--force", name], capture_output=True, timeout=60)
        return name

    def test_what_a_broken_run_left_behind_is_removed(self):
        """Only containers of this workspace. Another one can be in use."""
        mine, other = self.start(executing.workspace_of(load_project(self.config))), self.start("0" * 32)
        self.assertEqual(self.go()["removed"], [mine])
        found = subprocess.run([self.PROGRAM, "ps", "--filter", f"label={place.LABEL}", "--format", "{{.Names}}"], capture_output=True, text=True, timeout=60).stdout.split()
        self.assertNotIn(mine, found)
        self.assertIn(other, found)

    def test_an_interrupt_removes_the_container(self):
        self.write("docs/export.md", PAGE.replace("python rows.py data.csv --as csv", "sleep 300 # rows.py csv --as csv"))
        self.cli("snapshot", self.config)
        names, real = [], Docker.run

        def run(this, files, command, name):
            names.append((name, bool(command)))
            return real(this, files, command, name)

        def running() -> bool:
            return bool(names) and names[-1][1] and names[-1][0] in self.left()
        with patch.object(Docker, "run", run), patch.object(executing, "cancelled", running):
            self.cli("example", "run", self.config, "--permissions", self.elsewhere / "allowed.toml", code=130)
        self.assertIn("nothing is left behind", self.stderr)
        self.assertEqual(self.left(), [])


class BubblewrapTests(RealCase):
    ISOLATION, PROGRAM = "bwrap", (find("bwrap") or "") if sys.platform.startswith("linux") else ""

    def setUp(self):
        super().setUp()
        self.names, real = [], Bubblewrap.command

        def command(this, name):
            self.names.append(name)
            return real(this, name)
        self.enterContext(patch.object(Bubblewrap, "command", command))

    def left(self) -> list[str]:
        self.assertGreater(len(self.names), 1)
        return [x for x in self.names if place._running(x)]

    def test_a_weaker_sandbox_is_refused(self):
        real = Bubblewrap.command

        def shared(words):
            return [x for y in words for x in (("--unshare-user", "--unshare-pid", "--unshare-ipc", "--unshare-uts") if y == "--unshare-all" else (y,))]
        weaker = {"it has a network": shared, "the number of its processes is not limited": lambda words: [x for x in words if not x.startswith("--nproc")], "its memory is not limited": lambda words: [x for x in words if not x.startswith("--as=")],
                  "it sees variables": lambda words: [x for y in words for x in (("--setenv", "TOKEN", "x", y) if y == "--proc" else (y,))], "it sees files of this computer": lambda words: [x for y in words for x in (("--ro-bind", "/home", "/home", y) if y == "--proc" else (y,))]}
        for told, change in weaker.items():
            with self.subTest(told), patch.object(Bubblewrap, "command", lambda this, name, change=change: change(real(this, name))):
                self.cli("example", "run", self.config, "--permissions", self.elsewhere / "allowed.toml", code=2)
                self.assertIn(told, self.stderr)
                self.assertIn("Nothing was executed", self.stderr)

    def test_the_shipped_example(self):
        self.check_shipped()

    def test_an_example_in_a_sandbox(self):
        self.check_example()

    def test_a_sandbox_holds(self):
        self.check_hostile()

    def test_what_never_ends(self):
        self.check_endless()


if __name__ == "__main__":
    unittest.main()
