"""An isolated place for one run: a container, or a sandbox of Linux. It has to prove from the inside that it holds before anything is executed in it.

There is no network, no right that a usual program does not have, no file and no variable of this computer, and a limit for time, memory, processes and storage. The place is gone afterwards.
"""
from __future__ import annotations

from collections.abc import Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import sys
import tempfile
import time
from typing import Any

from ..assist.process import Done, Program, environment
from ..domain.errors import NotPermitted
from ..permissions import Execution
from .bundle import pack

MIB = 1024 * 1024
WORK = "/work"  # the only folder of the example, besides /tmp
LABEL = "kazproof.workspace"
NOBODY = 65534  # the user in a container, who owns no file of this computer
PATIENCE = 30  # seconds for a question to the program that isolates
STARTING = 20  # seconds that a place gets to start and to pack its results, besides the limit of the permission
LATE = 3  # seconds in which a run that was stopped can still appear
GONE = 15  # seconds until a place that was told to end has to be gone
FRAME = 256 * 1024  # what the archive needs around the files that come back
MOUNTS = r"/|/(proc|dev|sys)(/.*)?|/work|/tmp"  # what belongs to every place. Anything else would be a folder of this computer
OPEN = r"/work|/tmp|/(proc|dev)(/.*)?"  # what can be mounted for writing. The kernel guards the last two
VARIABLES = ("PATH", "HOME", "TMPDIR", "LANG", "TZ", "HOSTNAME", "PWD", "OLDPWD", "SHLVL", "_")  # what the place itself sets
# The first argument is a file of this computer that must not be visible. Without a command the script only looks around.
SCRIPT = r"""
set -u
umask 077
outside=$1; shift
cd /work || exit 97
mkdir in out out/files home || exit 97
tar -xf - || exit 98
{
  echo "user $(id -u)"
  grep -E '^(CapEff|CapBnd|NoNewPrivs|Seccomp):' /proc/self/status | tr -d ':' | tr '\t' ' '
  tail -n +3 /proc/net/dev | cut -d: -f1 | tr -d ' ' | sed 's/^/link /'
  for name in memory.max memory.swap.max pids.max; do [ -r "/sys/fs/cgroup/$name" ] && echo "$name $(cat "/sys/fs/cgroup/$name")"; done
  sed -n -e 's/^Max processes  *\([^ ]*\).*/processes \1/p' -e 's/^Max address space  *\([^ ]*\).*/address \1/p' -e 's/^Max cpu time  *\([^ ]*\).*/cpu \1/p' /proc/self/limits
  for folder in / /dev /usr /etc; do [ -d "$folder" ] && (: > "$folder/kazproof-probe") && echo "writable $folder"; done
  for folder in /work /tmp; do echo "storage $folder $(df -P -k "$folder" | tail -n 1 | tr -s ' ' | cut -d ' ' -f 2)"; done
  cut -d ' ' -f 5,6 /proc/self/mountinfo | sed 's/^/mount /'
  cat /proc/self/environ | tr '\0' '\n' | cut -d= -f1 | sed 's/^/variable /'
  seen=0; for one in /proc/[0-9]*; do seen=$((seen + 1)); done; echo "seen $seen"
  if [ -e "$outside" ]; then echo "outside visible"; else echo "outside hidden"; fi
  for one in /var/run/docker.sock /run/docker.sock /run/podman/podman.sock; do [ -e "$one" ] && echo "socket $one"; done
  echo "end yes"
} > out/facts 2>/dev/null
if [ $# -gt 0 ]; then
  (cd in && exec "$@") < /dev/null > out/stdout 2> out/stderr
  echo $? > out/code
  while IFS= read -r name; do
    if [ -f "in/$name" ] && [ ! -L "in/$name" ]; then mkdir -p "out/files/$(dirname "$name")" && cp "in/$name" "out/files/$name"; fi
  done < keep
fi 2>/dev/null
tar -cf - out
"""


@dataclass(frozen=True)
class Facts:
    """What the place looks like from the inside."""

    rows: tuple[tuple[str, str], ...]

    @staticmethod
    def read(text: str) -> Facts:
        return Facts(tuple((k, v) for line in text.splitlines() for k, _, v in [line.partition(" ")] if k))

    def one(self, name: str) -> str | None:
        return next((v for k, v in self.rows if k == name), None)

    def all(self, name: str) -> list[str]:
        return [v for k, v in self.rows if k == name]

    def number(self, name: str) -> int | None:
        value = self.one(name)
        return int(value) if value is not None and re.fullmatch(r"[0-9]{1,18}", value) else None


def _at_most(facts: Facts, name: str, limit: int, told: str) -> str:
    found = facts.number(name)
    return "" if found is not None and found <= limit else f"{told} is not limited"


def common(facts: Facts, rule: Execution, variables: Collection[str], mounts: str) -> list[str]:
    """What is wrong with a place, whatever made it. What it does not tell is wrong as well."""
    wrong = []
    if facts.number("user") in (None, 0):
        wrong.append("it runs with the rights of an administrator")
    if any(set(facts.one(k) or "x") != {"0"} for k in ("CapEff", "CapBnd")) or facts.one("NoNewPrivs") != "1":
        wrong.append("it could get special rights")
    if set(facts.all("link")) != {"lo"}:
        wrong.append("it has a network")
    mounted = [(place, options.split(",")) for place, _, options in (v.partition(" ") for v in facts.all("mount"))]
    if found := [*facts.all("writable"), *(place for place, options in mounted if "ro" not in options and not re.fullmatch(OPEN, place))]:
        wrong.append(f"it can write to {', '.join(sorted(set(found)))}")
    for folder in (WORK, "/tmp"):
        size = next((v.partition(" ")[2] for v in facts.all("storage") if v.partition(" ")[0] == folder), "")
        if not re.fullmatch(r"[0-9]{1,18}", size) or int(size) > rule.disk * 1024:
            wrong.append(f"its storage in {folder} is not limited")
    if unknown := sorted(set(facts.all("variable")) - {*VARIABLES, *variables}):
        wrong.append(f"it sees variables that are not its own, such as {unknown[0][:60]}")
    elif "PATH" not in facts.all("variable"):
        wrong.append("it does not tell which variables it sees")
    if facts.one("outside") != "hidden" or facts.all("socket") or not mounted or any(not re.fullmatch(f"{MOUNTS}|{mounts}", place) for place, _ in mounted):
        wrong.append("it sees files of this computer")
    if (seen := facts.number("seen")) is None or seen > 20:
        wrong.append("it sees other processes")
    if facts.one("end") != "yes":
        wrong.append("it did not tell everything about itself")
    return wrong


class Place:
    """Made for one command of KazProof. Every run in it gets a name and a new place of its own."""

    def __init__(self, rule: Execution, workspace: str):
        self.rule, self.workspace = rule, workspace
        self.folder = Path()
        self.about: dict[str, Any] = {}
        self._program: Program | None = None

    def __enter__(self) -> Place:
        self.folder = Path(tempfile.mkdtemp(prefix="kazproof-place-"))
        try:
            (self.folder / "outside").write_text("Nobody inside may see this file.\n", encoding="utf-8")
            (self.folder / "settings").mkdir()
            self.prepare()
        except BaseException:
            self.__exit__()
            raise
        return self

    def __exit__(self, *_: object) -> None:
        shutil.rmtree(self.folder, ignore_errors=True)

    def prepare(self) -> None:
        """Find out whether the place can be made at all. Raises NotPermitted if not."""

    def command(self, name: str) -> list[str]:
        raise NotImplementedError

    def problems(self, facts: Facts) -> list[str]:
        raise NotImplementedError

    def clean(self, name: str, *, late: bool = False) -> str:
        """Remove what is left of a run, and look whether it is gone. Returns what is not. `late` if the run was stopped, because its place can still be in the making then."""
        raise NotImplementedError

    def leftovers(self) -> list[str]:
        """Places of this workspace that a broken run left behind. Only one run at a time holds the workspace."""
        return []

    def stop(self) -> None:
        if self._program is not None:
            self._program.stop()

    def run(self, files: Mapping[str, bytes], command: Sequence[str], name: str) -> Done:
        """One run. `files` hold everything that the place gets, those of the example below `in`."""
        self._program = Program([*self.command(name), "-c", SCRIPT, "kazproof", str(self.folder / "outside"), *command], seconds=self.rule.seconds + STARTING, limit=self.rule.output * 1024 + FRAME, env=self.variables(), cwd=self.folder)
        return self._program.run(pack(files))

    def variables(self) -> dict[str, str]:
        return environment()

    def asked(self, *args: str) -> Done:
        """A short question to the program that isolates."""
        return Program([self.rule.program, *args], seconds=PATIENCE, limit=4 * MIB, env=self.variables(), cwd=self.folder).run()


def name_of() -> str:
    return f"kazproof-{secrets.token_hex(8)}"


def _line(data: bytes) -> str:
    rows = data.decode("utf-8", "replace").strip().splitlines()
    return re.sub(r"[^\x20-\x7e]", "?", rows[-1])[:200] if rows else "no message"


class Docker(Place):
    """A container of an image that is already on this computer."""

    ready = False  # until it is known where docker works

    def prepare(self) -> None:
        found = self.asked("context", "inspect", "--format", "{{.Endpoints.docker.Host}}")
        if found.code != 0:
            raise NotPermitted(f"docker does not answer: {found.missing or found.stopped or _line(found.err)}")
        self.host = found.out.decode("utf-8", "replace").strip()
        if not self.host.startswith(("unix://", "npipe://")):
            raise NotPermitted("docker would execute it on another computer, and KazProof sends no files there")
        self.ready = True
        known = self.asked("image", "inspect", "--format", "{{json .}}", self.rule.image)
        if known.code != 0:
            raise NotPermitted(f"docker cannot use the image {self.rule.image}: {known.missing or known.stopped or _line(known.err)}. KazProof loads none from elsewhere")
        try:
            data = json.loads(known.out)
            self.image, system, config = data["Id"], data["Os"], data.get("Config") or {}
        except (ValueError, KeyError, TypeError, AttributeError):
            raise NotPermitted(f"docker says nothing usable about the image {self.rule.image}") from None
        if system != "linux":
            raise NotPermitted(f"the image {self.rule.image} is for {system}, and only images for Linux can be isolated")
        if config.get("Volumes"):
            raise NotPermitted(f"the image {self.rule.image} asks for storage of its own, which would stay on this computer")
        self.given = [x.partition("=")[0] for x in config.get("Env") or ()]
        self.about = {"kind": "docker", "image": self.rule.image, "image_id": self.image}

    def variables(self) -> dict[str, str]:
        """With settings of its own, because docker would pass the proxies in those of the user on to every container."""
        return {**environment(), **({"DOCKER_CONFIG": str(self.folder / "settings"), "DOCKER_HOST": self.host} if self.ready else {})}

    def command(self, name: str) -> list[str]:
        rule, storage = self.rule, f"rw,exec,nosuid,nodev,size={self.rule.disk}m"
        return [rule.program, "run", "--interactive", "--rm", "--name", name, "--label", f"{LABEL}={self.workspace}", "--pull", "never", "--network", "none", "--read-only", "--cap-drop", "ALL",
                "--security-opt", "no-new-privileges", "--user", f"{NOBODY}:{NOBODY}", "--memory", f"{rule.memory}m", "--memory-swap", f"{rule.memory}m", "--pids-limit", str(rule.processes), "--cpus", "1", "--ipc", "none",
                "--log-driver", "none", "--hostname", "example", "--tmpfs", f"{WORK}:{storage},mode=0700,uid={NOBODY},gid={NOBODY}", "--tmpfs", f"/tmp:{storage},mode=1777", "--workdir", WORK,
                "--env", f"HOME={WORK}/home", "--env", "TMPDIR=/tmp", "--env", "LANG=C.UTF-8", "--env", "TZ=UTC", "--entrypoint", "sh", self.image]

    def problems(self, facts: Facts) -> list[str]:
        rule = self.rule
        return [*common(facts, rule, self.given, r"/etc/(hostname|hosts|resolv\.conf)"), *(x for x in (
            _at_most(facts, "memory.max", rule.memory * MIB, "its memory"), _at_most(facts, "memory.swap.max", 0, "its swapped memory"), _at_most(facts, "pids.max", rule.processes, "the number of its processes"),
            "" if facts.one("Seccomp") == "2" else "it can ask the kernel for everything") if x)]

    def _present(self, *condition: str) -> list[str]:
        found = self.asked("ps", "--all", "--no-trunc", "--filter", *condition, "--format", "{{.Names}}")
        if found.code != 0:
            return [f"unknown, docker does not answer: {found.missing or found.stopped or _line(found.err)}"]
        return found.out.decode("utf-8", "replace").split()

    def clean(self, name: str, *, late: bool = False) -> str:
        until, sure = time.monotonic() + GONE, time.monotonic() + (LATE if late else 0)
        while (left := self._present(f"name=^/?{name}$")) or time.monotonic() < sure:
            if left:
                self.asked("rm", "--force", "--volumes", name)
                if time.monotonic() > until:
                    return f"the container {name} is still there ({left[0]})"
            time.sleep(0.2)
        return ""

    def leftovers(self) -> list[str]:
        return [x for x in self._present(f"label={LABEL}={self.workspace}") if re.fullmatch(r"kazproof-[0-9a-f]{16}", x)]


class Bubblewrap(Place):
    """A sandbox out of the namespaces of Linux, with the programs of this computer and none of its other files. The limit for memory counts for each process."""

    def prepare(self) -> None:
        if not sys.platform.startswith("linux"):
            raise NotPermitted("bwrap exists only on Linux")
        found = self.asked("--version")
        if found.code != 0:
            raise NotPermitted(f"bwrap does not start: {found.missing or found.stopped or _line(found.err)}")
        self.about = {"kind": "bwrap", "version": found.out.decode("utf-8", "replace").strip()[:100]}

    def _programs(self) -> Iterable[str]:
        yield from ("--ro-bind", "/usr", "/usr")
        for name in ("/bin", "/sbin", "/lib", "/lib32", "/lib64"):
            if os.path.islink(name):
                yield from ("--symlink", os.readlink(name), name)
            elif os.path.isdir(name):
                yield from ("--ro-bind", name, name)
        for name in ("/etc/alternatives", "/etc/ld.so.cache"):
            yield from ("--ro-bind-try", name, name)

    def command(self, name: str) -> list[str]:
        rule, size = self.rule, str(self.rule.disk * MIB)
        return [rule.program, "--unshare-all", "--die-with-parent", "--new-session", "--clearenv", "--cap-drop", "ALL", "--hostname", name, *self._programs(), "--proc", "/proc", "--dev", "/dev", "--remount-ro", "/dev",
                "--size", size, "--perms", "0700", "--tmpfs", WORK, "--size", size, "--perms", "1777", "--tmpfs", "/tmp", "--chdir", WORK, "--setenv", "PATH", "/usr/local/bin:/usr/bin:/bin", "--setenv", "HOME", f"{WORK}/home",
                "--setenv", "TMPDIR", "/tmp", "--setenv", "LANG", "C.UTF-8", "--setenv", "TZ", "UTC", "--remount-ro", "/", "--",
                "/usr/bin/prlimit", f"--as={rule.memory * MIB}", f"--nproc={rule.processes}", f"--cpu={rule.seconds}", "--core=0", "/bin/sh"]

    def problems(self, facts: Facts) -> list[str]:
        rule = self.rule
        return [*common(facts, rule, (), r"/(usr|bin|sbin|lib|lib32|lib64)(/.*)?|/etc/(alternatives|ld\.so\.cache)"), *(x for x in (_at_most(facts, "address", rule.memory * MIB, "its memory"), _at_most(facts, "processes", rule.processes, "the number of its processes"),
                                                        _at_most(facts, "cpu", rule.seconds, "its computing time")) if x)]

    def clean(self, name: str, *, late: bool = False) -> str:
        """Every process of the sandbox ends with its first one. The name stands in the command of all that could be left."""
        until = time.monotonic() + GONE
        while left := _running(name):
            if time.monotonic() > until:
                return f"processes of {name} are still running ({', '.join(map(str, left))})"
            time.sleep(0.05)
        return ""


def _running(name: str) -> list[int]:
    """Processes of Linux with this word in their command."""
    found = []
    for entry in Path("/proc").iterdir():
        if entry.name.isdigit() and int(entry.name) != os.getpid():
            try:
                if name.encode() in (entry / "cmdline").read_bytes():
                    found.append(int(entry.name))
            except OSError:
                continue  # It ended in the meantime.
    return found


KINDS: dict[str, type[Place]] = {"docker": Docker, "bwrap": Bubblewrap}
