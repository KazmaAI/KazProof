"""What KazProof can use on this computer, and how a person gets it.

Looking starts only the questions in `ASKS`. They change nothing and stay on this computer. Installing starts only `winget` with one of the packages in `PACKAGES`, after a click that showed the command. No word of the page ever gets into a command.
"""
from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
import json
import os
from pathlib import Path
import platform
import re
import subprocess
import sys
import threading
import time
from typing import Any

from ...assist.process import Done, Program, environment
from ...domain.errors import Cancelled, NotPermitted
from ...report.fonts import Shelf
from ...report.typeset import Press
from ...sources import programs

READY, NEEDS_YOU, NOT_SET_UP = "ready", "needs_you", "not_set_up"
PATIENCE, LARGEST = 10, 64 * 1024  # seconds and bytes of one answer
LONGEST, NAP = 2 * 60 * 60, 0.2  # seconds of one installation, and between two looks whether it has to stop
SAID = 300  # signs of a program's own words that are shown
MERGES = (2, 38)  # the oldest Git that can compute a merge, see docs/CHECKS.md
LETTERS = "".join(chr(x) for x in (*range(0x0621, 0x063B), *range(0x0641, 0x064B)))  # Arabic
READS = ("eng", "ara")  # language data for scans
Tell = Callable[[str, str], None]  # what is being done, `install` or `check`, and the last words of the program that does it

# Every question that a look may ask, word by word.
ASKS: Mapping[str, tuple[tuple[str, ...], ...]] = {
    "git": (("--version",),),
    "xcode-select": (("-p",),),
    "tesseract": (("--version",), ("--list-langs",)),
    "docker": (("--version",), ("context", "inspect", "--format", "{{.Endpoints.docker.Host}}"), ("version", "--format", "{{.Server.Version}}")),
    "bwrap": (("--version",),),
}


@dataclass(frozen=True)
class Package:
    """One package of the catalog of `winget`. The page shows all of this before the click."""

    ident: str
    publisher: str
    home: str
    license: str
    terms: str  # where they can be read
    more: tuple[str, ...] = ()


# Checked with `winget show --id … --exact --source winget` on 24 December 2026. The installer of Tesseract gets the Arabic data by itself since version 5.5.6, if it is asked to.
PACKAGES: Mapping[str, Package] = {
    "git": Package("Git.Git", "The Git Development Community", "https://gitforwindows.org/", "GPL-2.0", "https://github.com/git-for-windows/build-extra/blob/HEAD/LICENSE.txt"),
    "tesseract": Package("tesseract-ocr.tesseract", "Tesseract-OCR community", "https://github.com/tesseract-ocr/tesseract", "Apache-2.0", "https://github.com/tesseract-ocr/tesseract/blob/HEAD/LICENSE", ("--custom", "/LANGUAGES=ara")),
    "docker": Package("Docker.DockerDesktop", "Docker Inc.", "https://www.docker.com/products/docker-desktop", "Docker Subscription Service Agreement", "https://www.docker.com/legal/docker-subscription-service-agreement"),
}
DATA = "https://github.com/tesseract-ocr/tessdata_fast"  # language data of the publisher of Tesseract, one file for each language
PAGES = {"git": "https://git-scm.com/downloads", "tesseract": "https://tesseract-ocr.github.io/tessdoc/Installation.html", "docker": "https://docs.docker.com/get-started/get-docker/"}  # for a person who installs it alone

# Commands to copy. KazProof never runs them.
COPIES: Mapping[str, Mapping[str, str]] = {
    "apt": {"git": "sudo apt install git", "tesseract": "sudo apt install tesseract-ocr tesseract-ocr-eng tesseract-ocr-ara", "docker": "sudo apt install docker.io", "bwrap": "sudo apt install bubblewrap", "font": "sudo apt install fonts-dejavu-core"},
    "dnf": {"git": "sudo dnf install git", "tesseract": "sudo dnf install tesseract tesseract-langpack-eng tesseract-langpack-ara", "docker": "sudo dnf install moby-engine", "bwrap": "sudo dnf install bubblewrap", "font": "sudo dnf install dejavu-sans-fonts"},
    "pacman": {"git": "sudo pacman -S git", "tesseract": "sudo pacman -S tesseract tesseract-data-eng tesseract-data-ara", "docker": "sudo pacman -S docker", "bwrap": "sudo pacman -S bubblewrap", "font": "sudo pacman -S ttf-dejavu"},
    "brew": {"git": "brew install git", "tesseract": "brew install tesseract tesseract-lang", "docker": "brew install --cask docker-desktop"},
}

# Where installers put their programs, for the time until the PATH of this window is current, and for those that never add themselves to it.
USUAL: Mapping[str, Mapping[str, tuple[str, ...]]] = {
    "win32": {"git": (r"%ProgramFiles%\Git\cmd", r"%LOCALAPPDATA%\Programs\Git\cmd"),
              "tesseract": (r"%ProgramFiles%\Tesseract-OCR", r"%LOCALAPPDATA%\Programs\Tesseract-OCR", r"%ProgramFiles(x86)%\Tesseract-OCR"),
              "docker": (r"%ProgramFiles%\Docker\Docker\resources\bin",), "winget": (r"%LOCALAPPDATA%\Microsoft\WindowsApps",)},
    "darwin": {"git": ("/opt/homebrew/bin", "/usr/local/bin"), "tesseract": ("/opt/homebrew/bin", "/usr/local/bin"), "brew": ("/opt/homebrew/bin", "/usr/local/bin"),
               "docker": ("/usr/local/bin", "/Applications/Docker.app/Contents/Resources/bin")},
}
NOTED = {"git": (r"SOFTWARE\GitForWindows", "InstallPath", "cmd"), "tesseract": (r"SOFTWARE\Tesseract-OCR", "InstallDir", "")}  # what their installers write into the registry
# An installer is a program of somebody else and needs to know the usual places of Windows. No other variable is handed on.
OF_WINDOWS = ("LOCALAPPDATA", "APPDATA", "PROGRAMDATA", "ALLUSERSPROFILE", "PUBLIC", "PROGRAMFILES", "PROGRAMFILES(X86)", "PROGRAMW6432", "COMMONPROGRAMFILES", "COMMONPROGRAMFILES(X86)", "COMMONPROGRAMW6432", "SYSTEMDRIVE",
              "HOMEDRIVE", "HOMEPATH", "USERNAME", "USERDOMAIN", "COMPUTERNAME", "OS", "NUMBER_OF_PROCESSORS", "PROCESSOR_ARCHITECTURE", "PSMODULEPATH")

# How an installation ended, by the exit code of `winget`. Its own list is shown by `winget error CODE`.
ENDS: Mapping[int, str] = {
    0: "done",
    **dict.fromkeys((0x8A150061, 0x8A15002B, 0x8A15010D, 0x8A15010E), "already"),
    **dict.fromkeys((0x8A15010C, 0x800704C7, 0x8A150005), "refused"),
    **dict.fromkeys((0x8A150107, 0x80072EE7, 0x80072EFD, 0x80072EE2, 0x80072EFE), "offline"),
    **dict.fromkeys((0x8A150008, 0x8A15002E, 0x8A150045, 0x8A15000F, 0x8A15000B), "download"),
    **dict.fromkeys((0x8A150011, 0x8A15002D), "unsafe"),
    0x8A150041: "terms", 0x8A150046: "source",
    **dict.fromkeys((0x8A150101, 0x8A150102, 0x8A150103, 0x8A150111), "busy"),
    **dict.fromkeys((0x8A150105, 0x8A150106), "space"),
    **dict.fromkeys((0x8A150109, 0x8A15010B), "restart"), 0x8A15010A: "restart_first",
    **dict.fromkeys((0x8A15003A, 0x8A15010F, 0x8A150019, 0x80070005), "policy"),
    **dict.fromkeys((0x8A150010, 0x8A150113), "unfit"), 0x8A150014: "gone", 0x8A150002: "old",
}
INSTALLER_FAILED = 0x8A150006


def words_of(package: Package) -> tuple[str, ...]:
    """What `winget` is told. An existing program is never changed, and nothing waits for an answer that nobody can give."""
    return ("install", "--id", package.ident, "--exact", "--source", "winget", *package.more, "--no-upgrade", "--accept-package-agreements", "--disable-interactivity")


def shown(package: Package) -> str:
    return subprocess.list2cmdline(("winget", *words_of(package)))


def rows_of(data: bytes, most: int = SAID) -> list[str]:
    """The lines of an output, whatever it is written in. Colors, bars, control signs and signs that turn a text around are left out, and of a long line its end stays."""
    marked = data[:2] in (b"\xff\xfe", b"\xfe\xff")
    text = data.decode("utf-16" if marked else "utf-16-le" if data[:400].count(0) * 3 > len(data[:400]) else "utf-8", "replace")
    text = re.sub(r"\x1b\[[0-?]*[ -/]*[@-~]", "", text)
    rows = ("".join(x if x.isprintable() and not "\u2500" <= x <= "\u259f" else " " for x in row) for row in re.split(r"[\r\n]+", text))
    return [" ".join(row.split())[-most:] for row in rows if row.strip()]


def _lines(done: Done) -> list[str]:
    """Some versions answer in the channel for errors."""
    return [*rows_of(done.out, 1000), *rows_of(done.err, 1000)]


def version(words: Sequence[str], pattern: str) -> str:
    return next((found[1] for x in words if (found := re.search(pattern + r"\s*v?(\d{1,5}(?:\.\d{1,9}){1,3})", x, re.IGNORECASE))), "")


def ended(code: int | None, words: str) -> str:
    """One word for what happened. The refusal of a permission can also stand in the words of an installer."""
    if code is None:
        return "limit"
    found = ENDS.get(code & 0xFFFFFFFF, "installer" if code & 0xFFFFFFFF == INSTALLER_FAILED else "failed")
    return "refused" if found == "installer" and re.search(r"\b1223\b|0x800704c7", words, re.IGNORECASE) else found


class Computer:
    """This computer. Tests put a stand-in in its place."""

    system = sys.platform

    def named(self, name: str) -> Path | None:
        """As KazProof itself looks for a program."""
        found = programs.find(name)
        return Path(found) if found else None

    def newer(self, name: str) -> Path | None:
        """In the PATH that a program gets which is started now. A running one keeps the old PATH, also after an installation."""
        return self._first(name, (x for root in _registry(r"SYSTEM\CurrentControlSet\Control\Session Manager\Environment", "Path", "Environment") for x in root.split(";")))

    def usual(self, name: str) -> Path | None:
        """Where its installer puts it, or wrote down that it did."""
        key, value, below = NOTED.get(name, ("", "", ""))
        noted = [os.path.join(x, below) for x in _registry(key, value)] if key else []
        return self._first(name, (*USUAL.get(self.system, {}).get(name, ()), *noted))

    def _first(self, name: str, folders: Any) -> Path | None:
        file = f"{name}.exe" if self.system == "win32" else name
        for folder in folders:
            path = Path(os.path.expandvars(folder.strip().strip('"'))) / file
            if path.is_absolute() and path.is_file() and os.access(path, os.X_OK):
                return path
        return None

    def where(self, name: str) -> tuple[Path | None, str]:
        """The program and how it was found: `path` as KazProof finds it, `newer` as it will after a new start, `usual` only in its own folder."""
        for way, look in (("path", self.named), ("newer", self.newer), ("usual", self.usual)):
            if found := look(name):
                return found, way
        return None, ""

    def adopt(self, folder: Path) -> None:
        """Take over a folder that the PATH of new programs names already, so that nobody has to start KazProof again. It holds for this process only."""
        os.environ["PATH"] = os.pathsep.join(x for x in (os.environ.get("PATH", ""), str(folder)) if x)

    def command(self, place: Path) -> list[str]:
        return [str(place)]

    def ask(self, name: str, place: Path, *words: str, **more: str) -> Done:
        """One question out of `ASKS`, with an end to waiting. A program that hangs is ended."""
        if words not in ASKS.get(name, ()):
            raise NotPermitted(f"looking never starts {name} {' '.join(words)}".rstrip())
        return Program([*self.command(place), *words], seconds=PATIENCE, limit=LARGEST, env={**environment(), **more}, cwd=place.parent).run()

    def install(self, place: Path, part: str, tell: Tell, stopped: Callable[[], bool]) -> tuple[int | None, str]:
        """Exit code and last words of `winget`. Stopping ends `winget` and not the installer of the publisher, because half an installation is worse than a whole one."""
        words = words_of(PACKAGES[part])
        process = subprocess.Popen([*self.command(place), *words], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, env=environment(*OF_WINDOWS), cwd=place.parent,
                                   creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        last = [b""]

        def read() -> None:
            while chunk := process.stdout.read1(65536):
                last[0] = (last[0] + chunk)[-LARGEST:]
                tell("install", "".join(rows_of(last[0])[-1:]))
        reader = threading.Thread(target=read, daemon=True)
        reader.start()
        until = time.monotonic() + LONGEST
        try:
            while process.poll() is None:
                if stopped():
                    raise Cancelled("stopped. An installer that had already begun goes on by itself, so check again in a few minutes")
                if time.monotonic() > until:
                    return None, " ".join(rows_of(last[0]))[-SAID:]
                time.sleep(NAP)
        finally:
            if process.poll() is None:
                process.kill()
                process.wait()
            reader.join(5)
            if not reader.is_alive():  # A program that was just installed and started can still hold the other end.
                process.stdout.close()
        return process.returncode, " ".join(rows_of(last[0]))[-SAID:]

    def shelf(self) -> Shelf:
        return Shelf()


def _registry(machine: str, value: str, person: str | None = None) -> list[str]:
    """A text of the registry of Windows, for all people and for this one. Elsewhere there is none."""
    if sys.platform != "win32":
        return []
    import winreg
    found = []
    for root, key in ((winreg.HKEY_LOCAL_MACHINE, machine), (winreg.HKEY_CURRENT_USER, machine if person is None else person)):
        try:
            with winreg.OpenKey(root, key) as opened:
                text = winreg.QueryValueEx(opened, value)[0]
        except OSError:
            continue
        if isinstance(text, str) and text:
            found.append(text)
    return found


# The parts ---------------------------------------------------------------------------------------------------------

def _part(ident: str, state: str, *, place: Path | str = "", version: str = "", why: str = "", **more: Any) -> dict[str, Any]:
    """`why` names the sentence that says what a person can do. Every sentence stands in the texts of the page."""
    return {"id": ident, "state": state, "optional": ident not in ("python", "browser"), "place": str(place), "version": version, "why": why, **more}


def _asked(here: Computer, name: str, place: Path, pattern: str) -> tuple[str, str]:
    """The version, or why there is none."""
    done = here.ask(name, place, "--version")
    found = version(_lines(done), pattern) if done.code == 0 else ""
    return found, "" if found else "silent" if done.stopped == "time" else "broken"


def _python(here: Computer) -> dict[str, Any]:
    return _part("python", READY, place=sys.executable or "", version=platform.python_version())


def _browser(here: Computer) -> dict[str, Any]:
    """The page that asks is shown in it."""
    return _part("browser", READY)


def _font(here: Computer) -> dict[str, Any]:
    shelf = here.shelf()
    if Press(shelf).lacking("A" + LETTERS):
        return _part("font", NOT_SET_UP)
    font = shelf.pick(LETTERS[0], "regular")
    return _part("font", READY, place=shelf.found.get(font.label.casefold(), "") if font else "")


def _git(here: Computer) -> dict[str, Any]:
    place, way = here.where("git")
    if place and here.system == "darwin" and place == Path("/usr/bin/git"):  # Without the tools of Apple this file only opens a window that offers them.
        tools = here.named("xcode-select")
        if tools is None or here.ask("xcode-select", tools, "-p").code != 0:
            place = None
    if place is None:
        return _part("git", NOT_SET_UP)
    found, why = _asked(here, "git", place, "git version")
    if way == "newer":
        here.adopt(place.parent)
    if not why and way == "usual":
        why = "path"  # KazProof looks for Git by its name only.
    elif not why and tuple(map(int, found.split(".")[:2])) < MERGES:
        why = "old"
    return _part("git", NEEDS_YOU if why else READY, place=place, version=found, why=why)


def _tesseract(here: Computer) -> dict[str, Any]:
    place, _ = here.where("tesseract")
    if place is None:
        return _part("tesseract", NOT_SET_UP)
    found, why = _asked(here, "tesseract", place, "tesseract")
    if why:
        return _part("tesseract", NEEDS_YOU, place=place, why=why)
    rows = _lines(done := here.ask("tesseract", place, "--list-langs"))
    if done.code != 0 or not rows:
        return _part("tesseract", NEEDS_YOU, place=place, version=found, why="silent" if done.stopped == "time" else "broken")
    known = [x for x in rows[1:] if re.fullmatch(r"[A-Za-z0-9_/-]{1,40}", x)]
    folder = re.search(r'"([^"]+)"', rows[0])
    lacking = [x for x in READS if x not in known]
    why = "arabic" if lacking == ["ara"] else "english" if lacking == ["eng"] else "languages" if lacking else ""
    spoken = "+".join(x for x in READS if x in known)
    line = [str(place), "stdin", "stdout", "-l", spoken, *(["--psm", "1"] if "osd" in known else []), "hocr"]  # Finding the direction of a page needs data as well.
    return _part("tesseract", NEEDS_YOU if why else READY, place=place, version=found, why=why, languages=[x for x in known if x in READS], folder=os.path.normpath(folder[1]) if folder else "",
                 files=[f"{x}.traineddata" for x in lacking], data=DATA, line=f"command = {json.dumps(line, ensure_ascii=False)}" if spoken else "")


def _docker(here: Computer) -> dict[str, Any]:
    place, _ = here.where("docker")
    if place is None:
        return _part("docker", NOT_SET_UP)
    found, why = _asked(here, "docker", place, "docker version")
    if not why:
        host = here.ask("docker", place, "context", "inspect", "--format", "{{.Endpoints.docker.Host}}")
        address = host.out.decode("utf-8", "replace").strip()
        if host.stopped == "time":
            why = "silent"
        elif host.code != 0:
            why = "broken"
        elif not address.startswith(("unix://", "npipe://")):
            why = "remote"  # It is not asked any further, because that would be a connection.
        else:
            answer = here.ask("docker", place, "version", "--format", "{{.Server.Version}}", DOCKER_HOST=address)
            why = "" if answer.code == 0 else "stopped"
    return _part("docker", NEEDS_YOU if why else READY, place=place, version=found, why=why, line=f"program = {json.dumps(str(place), ensure_ascii=False)}")


def _bwrap(here: Computer) -> dict[str, Any]:
    place, _ = here.where("bwrap")
    if place is None:
        return _part("bwrap", NOT_SET_UP)
    found, why = _asked(here, "bwrap", place, "bubblewrap")
    return _part("bwrap", NEEDS_YOU if why else READY, place=place, version=found, why=why, line=f"program = {json.dumps(str(place), ensure_ascii=False)}")


PARTS: Mapping[str, Callable[[Computer], dict[str, Any]]] = {"python": _python, "browser": _browser, "font": _font, "git": _git, "tesseract": _tesseract, "docker": _docker, "bwrap": _bwrap}
ISOLATING = ("docker", "bwrap")  # one of them is enough


def parts_of(system: str) -> list[str]:
    return [x for x in PARTS if x != "bwrap" or system.startswith("linux")]


def _ways(here: Computer, part: dict[str, Any], winget: bool, manager: str) -> dict[str, Any]:
    """How a person gets a part that is not there. On Windows with a click, elsewhere with a command to copy."""
    package = PACKAGES.get(part["id"])
    lacking = part["state"] == NOT_SET_UP
    told = {"page": PAGES.get(part["id"], "") if lacking else "", "install": None, "copy": ""}
    if here.system != "win32":
        if lacking or part["why"] in ("arabic", "english", "languages"):
            told["copy"] = COPIES.get(manager, {}).get(part["id"], "")
    elif package and lacking and winget:
        told["install"] = {"command": shown(package), "publisher": package.publisher, "home": package.home, "license": package.license, "terms": package.terms}
    return {**part, **told}


def missing(found: Sequence[tuple[str, bool]]) -> list[str]:
    """Which parts are not there. Of two that do the same one is enough."""
    there = {ident for ident, yes in found if yes}
    return [ident for ident, yes in found if not yes and not (ident in ISOLATING and there & set(ISOLATING))]


def look(here: Computer) -> dict[str, Any]:
    """Every part with its state. Nothing is installed or changed, and nothing leaves this computer."""
    idents = parts_of(here.system)
    with ThreadPoolExecutor(len(idents)) as pool:
        found = list(pool.map(lambda x: PARTS[x](here), idents))
    winget = here.system == "win32" and here.where("winget")[0] is not None
    manager = "" if here.system == "win32" else next((x for x in COPIES if (x == "brew") == (here.system == "darwin") and here.where(x)[0]), "")
    return {"system": "windows" if here.system == "win32" else "mac" if here.system == "darwin" else "linux", "winget": winget,
            "missing": missing([(x["id"], x["state"] != NOT_SET_UP) for x in found]), "parts": [_ways(here, x, winget, manager) for x in found]}


def glance(here: Computer) -> list[str]:
    """Which parts are not there, without starting any program."""
    idents = parts_of(here.system)
    return missing([(x, _font(here)["state"] == READY if x == "font" else x in ("python", "browser") or here.where(x)[0] is not None) for x in idents])


def install(here: Computer, part: str, tell: Tell, stopped: Callable[[], bool]) -> dict[str, Any]:
    """Install one part of the list and look again. What was found counts, and not what an installer says."""
    if here.system != "win32" or part not in PACKAGES:
        raise NotPermitted("KazProof installs only the parts of its own list, and only on Windows")
    tell("check", "")
    before = PARTS[part](here)
    code, words = None, ""
    if before["state"] != NOT_SET_UP:
        end = "already"
    elif (winget := here.where("winget")[0]) is None:
        end = "nowinget"
    else:
        try:
            code, words = here.install(winget, part, tell, stopped)
            end = ended(code, words)
        except OSError as error:
            end, words = "nostart", str(error.strerror or error)[:SAID]
    tell("check", "")
    now = PARTS[part](here)
    return {"part": part, "end": end, "found": now["state"] != NOT_SET_UP, "ready": now["state"] == READY, "code": "" if not code else f"0x{code & 0xFFFFFFFF:08X}", "said": words}
