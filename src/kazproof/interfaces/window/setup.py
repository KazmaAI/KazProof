"""Put KazProof on a computer with Windows and take it away again, for one account and without an administrator.

**One file, and why it is a `.cmd`.** `KazProof-Setup-VERSION.cmd` is a short start script with a ZIP archive behind it. The script
looks for a Python and hands the whole file to it, and Python runs a file that ends with a ZIP archive. The other ways, and why not:

- A `.exe` needs a compiler. Windows brings one for C#, but its result differs from computer to computer, exists only on Windows, and
  nobody can read what is in it. Without a certificate that costs money, Windows stops an unknown program with "Windows protected your
  PC" and hides the way on, and virus scanners often take small unknown programs for harmful ones.
- A `.pyzw` alone does nothing on a computer without Python, and that is the usual computer.
- An `.msi` can neither look for a Python nor offer one, and a `.vbs` relies on a part that Windows is about to lose.

The script can be read with any editor, the archive opens with any ZIP program, and the same revision gives the same bytes on every
system. The price is a console window for the moment in which Python is looked for, once, at the setup. KazProof itself starts
with `pythonw`, which has none. Windows asks before it starts a downloaded file whose publisher it does not know, and with Smart App
Control it refuses. `docs/FIRST-STEPS.md` says so.

**What is made** is a fixed set of parts (`PARTS`), each with one place in the code. The list `installed.json` only names the parts
that exist. So the removal takes exactly these, and a changed list cannot send it to another folder. Every step says how to
undo itself. If one fails, all are undone in reverse order, and an older version that was there works as before. The settings of the
window and the projects lie elsewhere and are not touched. Only the removal deletes the settings, and only if the person ticks that.

**The links start the kept setup file** with the word `--start`, and not `pythonw` itself. An environment is only a pointer to the Python
that it was made from. If somebody removes that one, Windows shows "Python venv launcher is sorry to say", in English and with no way on.
The file is still there then, because every Windows can run its script. It tries the program first. If that does not answer, it offers
the repair and looks for another Python. Its black window is small in the bar of Windows and gone after a moment. A script of its own for
this, as in an earlier version, would stay behind when somebody removes KazProof with the setup file of a version that does not know it.

This module and `computer.py` use the standard library only, because the setup file carries them without the rest of KazProof.
"""
from __future__ import annotations

from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager, suppress
from dataclasses import dataclass, replace
import json
import os
from pathlib import Path
import re
import shutil
import sys
import tempfile
import time
from typing import Any
import zipfile

from ...sources.programs import find
from .computer import EXPANDED, NUMBER, TEXT, Computer
from .program import FILES, MODULE, STARTED, Only

NAME, LIST, VERSION = "KazProof", "installed.json", 1
KEY = r"Software\Microsoft\Windows\CurrentVersion\Uninstall\KazProof"
EVERYBODY = r"SYSTEM\CurrentControlSet\Control\Session Manager\Environment"
OLDEST = (3, 11)
PARTS = ("env", "keep", "icon", "menu", "desktop", "command", "entry")
CHANGING = {"CD", "DATE", "TIME", "RANDOM", "ERRORLEVEL", "CMDCMDLINE", "CMDEXTVERSION"}  # variables of a black window that no list of variables holds
OPTIONAL = ("menu", "desktop", "command")  # A person can add and remove these one by one, also after an installation with pip.
SETUP, PIP, SOURCE = "setup", "pip", "source"
START = "--start"  # the word for the kept file. `tools/setup_file.py` holds what it does then.
TEXTS = Path(__file__).with_name("web") / "texts"
Tell = Callable[[str], None]


class Refused(Exception):
    """Something that has to change before the setup can go on. `name` is a text in both languages, and `detail` a path or the words of another program."""

    def __init__(self, name: str, detail: object = "", **values: object):
        super().__init__(name)
        self.name, self.detail, self.values = name, str(detail), values

    def told(self, language: str) -> str:
        return say(language, self.name, **self.values)

    def __str__(self) -> str:
        return f"{self.told('en')} {self.detail}".strip()


class Failed(Refused):
    """The step `step` went wrong. Everything was undone, except for what `left` names."""

    def __init__(self, step: str, reason: object, left: list[str]):
        super().__init__("windows.failed", reason, step=step)
        self.step, self.left = step, left

    def told(self, language: str) -> str:
        return say(language, self.name, step=say(language, f"windows.step.{self.step}"))


_said: dict[str, dict[str, str]] = {}


def texts(language: str) -> dict[str, str]:
    """Read once, because the removal deletes the file that they come from."""
    if language not in _said:
        name = f"windows.{language}.json"
        path = TEXTS / name
        if path.is_file():
            data = path.read_bytes()
        else:  # inside of the setup file
            data = __loader__.get_data(str(path))  # type: ignore[name-defined]
        _said[language] = json.loads(data)
    return _said[language]


def say(language: str, name: str, **values: object) -> str:
    return re.sub(r"\{(\w+)\}", lambda m: str(values.get(m[1], m[0])), texts(language).get(name, name))


# What is there -------------------------------------------------------------------------------

@dataclass(frozen=True)
class Listing:
    way: str = SETUP
    program: str = ""  # version
    parts: tuple[str, ...] = ()
    done: bool = True


class Layout:
    """Where each part lies. Only this class knows it."""

    def __init__(self, computer: Computer):
        self.root = root = computer.programs
        self.env, self.before, self.gone = root / "env", root / "env-before", root / "env-removed"
        self.keep, self.icon, self.bin, self.list = root / "setup.cmd", root / "KazProof.ico", root / "bin", root / LIST
        self.former = root / "start.cmd"  # An earlier version made it.
        self.command = self.bin / "kazproof.exe"
        self.python, self.windowed = self.env / "Scripts/python.exe", self.env / "Scripts/pythonw.exe"
        self.links = {"menu": computer.menu / f"{NAME}.lnk", "desktop": computer.desktop / f"{NAME}.lnk"}


def listing(computer: Computer) -> Listing | None:
    """What a setup says it made. A list that cannot be read counts as one of a setup that did not end, so that everything can be repaired or removed."""
    path = Layout(computer).list
    try:
        found = json.loads(path.read_text(encoding="utf-8"))
        if found["version"] != VERSION or found["way"] not in (SETUP, PIP) or not isinstance(found["program"], str) or not isinstance(found["done"], bool):
            raise ValueError("another form")
        return Listing(found["way"], found["program"], tuple(p for p in PARTS if p in found["parts"]), found["done"])
    except FileNotFoundError:
        return None
    except (OSError, ValueError, KeyError, TypeError, RecursionError):
        return Listing(SETUP, "", PARTS, False)


def _written(said: Listing) -> bytes:
    return json.dumps({"version": VERSION, "way": said.way, "program": said.program, "parts": list(said.parts), "done": said.done}, indent=1).encode("ascii")


def patiently(act: Callable[[], None]) -> None:
    """A virus scanner holds new files for a moment, and Windows then refuses to move or delete them."""
    for pause in (0.1, 0.3, 1.0, 2.0):
        try:
            return act()
        except OSError:
            time.sleep(pause)
    act()


def put(path: Path, data: bytes) -> None:
    """The old file or the whole new one."""
    path.parent.mkdir(parents=True, exist_ok=True)
    new = path.with_name(path.name + ".new")
    try:
        new.write_bytes(data)
        patiently(lambda: os.replace(new, path))
    finally:
        new.unlink(missing_ok=True)


def ours(computer: Computer, link: Path) -> bool:
    """A link of this name that starts something else belongs to the person."""
    return link.is_file() and MODULE in computer.read_link(link)[1]


def entries(computer: Computer) -> tuple[list[str], int]:
    found = computer.registry.read("Environment", "Path")
    return ([x for x in str(found[0]).split(";") if x], found[1]) if found else ([], EXPANDED)


def _others(computer: Computer) -> list[str]:
    """The Path without our folder."""
    own = os.path.normcase(str(Layout(computer).bin))
    return [x for x in entries(computer)[0] if os.path.normcase(os.path.expandvars(x).rstrip("\\/")) != own]


def on_path(computer: Computer) -> bool:
    return len(_others(computer)) < len(entries(computer)[0])


def _first(folders: list[str]) -> Path | None:
    for folder in folders:
        inside = Path(os.path.expandvars(folder.strip().strip('"')))
        for kind in (".com", ".exe", ".bat", ".cmd"):
            if inside.is_absolute() and (found := inside / f"kazproof{kind}").is_file():
                return found
    return None


def answers(computer: Computer, *, everybody: bool = False) -> Path | None:
    """What a new terminal starts for `kazproof`. Windows looks into the folders of everybody first, and then into those of this account."""
    held = computer.registry.read(EVERYBODY, "Path", everyone=True)
    return _first([*(str(held[0]).split(";") if held else ()), *([] if everybody else entries(computer)[0])])


def present(computer: Computer, part: str) -> bool:
    at = Layout(computer)
    if part in at.links:
        return ours(computer, at.links[part])
    if part == "command":
        return at.command.is_file() and on_path(computer)
    if part == "entry":
        return computer.registry.values(KEY) is not None
    return {"env": at.env, "keep": at.keep, "icon": at.icon}[part].exists()


# Undoing -------------------------------------------------------------------------------------

class Work:
    """What was made, each with the way back."""

    def __init__(self) -> None:
        self.back: list[tuple[str, Callable[[], None]]] = []

    def undo(self) -> list[str]:
        """In reverse order. One that fails does not hold up the others, and is told."""
        left = []
        while self.back:
            what, act = self.back.pop()
            try:
                act()
            except OSError as error:
                left.append(f"{what} ({error.strerror or error})")
        return left

    def file(self, path: Path, data: bytes | None) -> None:
        """Write a file, or delete it with None. The way back brings the former one."""
        former = path.read_bytes() if path.is_file() else None

        def back() -> None:
            if former is None:
                path.unlink(missing_ok=True)
            else:
                put(path, former)
        self.back.append((str(path), back))
        if data is None:
            path.unlink(missing_ok=True)
        else:
            put(path, data)

    def folder(self, path: Path) -> None:
        for one in reversed([path, *path.parents]):
            if not one.exists():
                self.back.append((str(one), lambda one=one: one.rmdir()))
                one.mkdir()

    def value(self, computer: Computer, key: str, name: str, value: Any, kind: int) -> None:
        former = computer.registry.read(key, name)

        def back() -> None:
            if former is None:
                computer.registry.drop(key, name)
            elif computer.registry.read(key, name) != former:
                computer.registry.write(key, name, *former)
        self.back.append((f"{key}\\{name}", back))
        computer.registry.write(key, name, value, kind)


def away(path: Path) -> None:
    """Delete a folder with everything in it. Links in it are deleted and not followed."""
    def writable(function: Callable[[str], None], target: str, _: object) -> None:
        os.chmod(target, 0o700)
        function(target)
    if path.exists():
        patiently(lambda: shutil.rmtree(path, **{"onexc" if sys.version_info >= (3, 12) else "onerror": writable}))


# The optional parts --------------------------------------------------------------------------

@dataclass(frozen=True)
class Running:
    """What a link and the command have to start."""

    windowed: Path  # pythonw.exe
    command: Path | None  # kazproof.exe
    icon: Path
    starter: Path | None = None  # the kept setup file, if it can start the program


def black() -> str:
    """The program of Windows that runs a script."""
    return f'{os.environ.get("SYSTEMROOT", "C:/Windows")}\\System32\\cmd.exe'


def _link(computer: Computer, work: Work, part: str, runs: Running) -> None:
    path = Layout(computer).links[part]
    if path.exists() and not ours(computer, path):
        raise Refused("windows.foreign", path)
    former = path.read_bytes() if path.is_file() else None
    work.back.append((str(path), lambda: path.unlink(missing_ok=True) if former is None else put(path, former)))
    words = " ".join(STARTED)
    if runs.starter:
        computer.link(path, Path(black()), f'/d /c ""{runs.starter}" {START} {words}"', runs.icon, "KazProof")
    else:
        computer.link(path, runs.windowed, words, runs.icon, "KazProof")


def _command(computer: Computer, work: Work, runs: Running) -> None:
    """A folder with nothing but `kazproof` gets onto the Path. That of the environment also holds `python` and `pip`, and would take their place.

    It stands first, because an older KazProof that came with pip would answer otherwise. It is in the way of nothing else."""
    at = Layout(computer)
    if runs.command is None or not runs.command.is_file():
        raise Refused("windows.nocommand")
    work.folder(at.bin)
    work.file(at.command, runs.command.read_bytes())
    if not on_path(computer) or answers(computer) != at.command:
        work.back.append(("Path", computer.announce))
        work.value(computer, "Environment", "Path", ";".join([str(at.bin), *_others(computer)]), entries(computer)[1])
        computer.announce()


def _drop(computer: Computer, part: str) -> None:
    """Take one optional part away. What is not ours any more stays."""
    at = Layout(computer)
    if part in at.links:
        if ours(computer, at.links[part]):
            at.links[part].unlink()
        return
    if on_path(computer):
        computer.registry.write("Environment", "Path", ";".join(_others(computer)), entries(computer)[1])
        computer.announce()
    at.command.unlink(missing_ok=True)
    _empty(at.bin)


def _empty(folder: Path) -> None:
    if folder.is_dir() and not any(folder.iterdir()):
        folder.rmdir()


def _starts(path: Path) -> bool:
    """Whether this setup file knows the word. That of an earlier version would open the setup."""
    try:
        with path.open("rb") as file:
            return f'"{START}"'.encode("ascii") in file.read(4000)
    except OSError:
        return False


def running(computer: Computer) -> tuple[str, Running]:
    """How the KazProof came here that runs now, and what a link to it has to start."""
    import sysconfig
    from importlib import metadata
    at, icon = Layout(computer), Path(__file__).with_name("web") / "kazproof.ico"
    if at.env.is_dir() and at.env.samefile(sys.prefix):
        return SETUP, Running(at.windowed, at.env / "Scripts/kazproof.exe", at.icon, at.keep if _starts(at.keep) else None)
    scripts = [Path(sysconfig.get_path("scripts", scheme), "kazproof.exe") for scheme in (sysconfig.get_default_scheme(), sysconfig.get_preferred_scheme("user"))]
    command = next((p for p in scripts if p.is_file()), None)
    try:
        metadata.version("kazproof")
        way = PIP
    except metadata.PackageNotFoundError:
        way = SOURCE
    return way, Running(Path(sys.executable).with_name("pythonw.exe"), command, icon)


def same(computer: Computer, *paths: Path) -> None:
    """Windows puts the value into a link, the Path and the list of installed apps if a folder is called like `%OS%`. All of them would lead elsewhere, and some without a word."""
    held = {name.upper() for name in computer.environ} | CHANGING
    for path in paths:
        if found := next((n for n in re.findall(r"%(?=([^%]+)%)", str(path)) if n.upper() in held), None):
            raise Refused("windows.percent", path, word=f"%{found}%")


def attach(computer: Computer, part: str) -> None:
    """Add one optional part for the KazProof that runs now, also if it came with pip."""
    if not computer.windows:
        raise Refused("windows.onlywindows")
    way, runs = running(computer)
    if way == SOURCE:
        raise Refused("windows.source")
    if stored(computer):
        raise Refused("windows.store")
    same(computer, computer.programs, runs.windowed)
    if part in ("menu", "desktop") and (not runs.windowed.is_file() or computer.run([runs.windowed.with_name("python.exe"), *STARTED[:2], "-X", "utf8", "-c", f"import {MODULE}"])[0]):
        raise Refused("windows.nostart", runs.windowed)
    found = listing(computer) or Listing(way, "", (), True)
    work = Work()
    try:
        work.folder(computer.programs)
        if part == "command":
            _command(computer, work, runs)
        else:
            _link(computer, work, part, runs)
        work.file(Layout(computer).list, _written(replace(found, parts=tuple(p for p in PARTS if p in (*found.parts, part)))))
    except Refused:
        work.undo()
        raise
    except OSError as error:
        raise Failed(part, error.strerror or error, work.undo()) from error


def detach(computer: Computer, part: str) -> None:
    if not computer.windows:
        raise Refused("windows.onlywindows")
    _drop(computer, part)
    if found := listing(computer):
        rest = tuple(p for p in found.parts if p != part)
        if rest or found.way == SETUP:
            put(Layout(computer).list, _written(replace(found, parts=rest)))
        else:
            Layout(computer).list.unlink()
            _empty(computer.programs)


def stored(computer: Computer) -> bool:
    """A Python from the Microsoft Store sees its own copy of the folders of this account. Windows would not find what it makes there."""
    return "windowsapps" in str(computer.python).lower() or "windowsapps" in sys.base_prefix.lower()


def state(computer: Computer) -> dict[str, Any]:
    """How KazProof is put on this computer. Nothing is changed."""
    way, runs = running(computer)
    found = listing(computer) if computer.windows else None
    usual = answers(computer) if computer.windows else find("kazproof")
    own = (runs.command, Layout(computer).command if found is None or found.way == way else None)
    return {"way": way, "windows": computer.windows, "python": sys.version.split()[0], "folder": str(computer.programs if way == SETUP else Path(__file__).parents[2]), "settings": str(computer.settings),
            "parts": {p: computer.windows and present(computer, p) for p in OPTIONAL}, "found": str(usual or ""), "another": computer.windows and usual is not None and usual not in own, "listed": list(found.parts) if found else []}


# Installing ----------------------------------------------------------------------------------

@dataclass(frozen=True)
class Package:
    """The setup file."""

    version: str
    wheel: str  # its name
    data: bytes
    icon: bytes
    whole: bytes  # the file itself, kept for the removal

    @staticmethod
    def read(path: Path) -> Package:
        with zipfile.ZipFile(path) as held:
            about = json.loads(held.read("package/about.json"))
            return Package(about["version"], about["wheel"], held.read(f"package/{about['wheel']}"), held.read("package/KazProof.ico"), path.read_bytes())


@dataclass(frozen=True)
class Wish:
    desktop: bool = False
    command: bool = True

    @property
    def parts(self) -> tuple[str, ...]:
        return tuple(p for p in PARTS if p not in ("desktop", "command") or getattr(self, p))


Line = tuple[str, str]  # a text in both languages, and a path that belongs to it


def plan(computer: Computer, wish: Wish) -> dict[str, list[Line]]:
    """What the setup would make, take away and leave, before anything happens."""
    at, found = Layout(computer), listing(computer)
    makes = [("windows.plan.env", str(at.root)), ("windows.plan.menu", str(at.links["menu"]))]
    makes += [("windows.plan.desktop", str(at.links["desktop"]))] if wish.desktop else []
    makes += [("windows.plan.command", str(at.bin))] if wish.command else []
    makes += [("windows.plan.entry", "")]
    other, first = answers(computer), answers(computer, everybody=True)
    knows = [] if other in (None, at.command) else [("windows.plan.other" if wish.command and first is None else "windows.plan.otherstays", str(other))]
    drops = [(f"windows.plan.no{p}", "") for p in ("desktop", "command") if found and p in found.parts and not getattr(wish, p)]
    return {"makes": makes, "drops": drops, "stays": [*knows, ("windows.plan.settings", str(computer.settings)), ("windows.plan.offline", "")]}


def check(computer: Computer) -> None:
    """Reasons not to begin."""
    if not computer.windows:
        raise Refused("windows.onlywindows")
    if stored(computer):
        raise Refused("windows.store")
    runs, signed = computer.accounts()
    if runs and signed and runs[:20].casefold() != signed[:20].casefold():  # Windows cuts long names in some places.
        raise Refused("windows.account", person=signed, other=runs)
    same(computer, computer.programs)
    if listing(computer) is None and computer.programs.exists() and any(computer.programs.iterdir()):
        raise Refused("windows.occupied", computer.programs)


@contextmanager
def _alone(computer: Computer) -> Iterator[Only]:
    """Not while the window is open, and nobody can open it meanwhile. Windows would let us move the folder of a program that runs, and its window would then lose its pages."""
    only = Only(computer.settings)
    if only.path.is_file() and not only.take():
        raise Refused("windows.open")
    try:
        yield only
    finally:
        only.give_back()


def _move(old: Path, new: Path) -> None:
    """Windows refuses this if a program has a file of the folder open."""
    try:
        patiently(lambda: old.rename(new) and None)
    except PermissionError:
        raise Refused("windows.open") from None


def _repair(computer: Computer) -> None:
    """The computer went off in the middle of an earlier setup. The version from before comes back, or what is half made goes."""
    at, found = Layout(computer), listing(computer)
    if at.before.exists():
        if found and found.done:
            away(at.before)
        else:
            away(at.env)
            patiently(lambda: at.before.rename(at.env) and None)
    away(at.gone)


def install(computer: Computer, package: Package, wish: Wish = Wish(), tell: Tell = lambda step: None) -> None:
    """Every step or none."""
    check(computer)
    with _alone(computer):
        _install(computer, package, wish, tell)


def _install(computer: Computer, package: Package, wish: Wish, tell: Tell) -> None:
    at, work, step = Layout(computer), Work(), "folder"

    def begin(name: str) -> None:
        nonlocal step
        step = name
        tell(name)

    def ran(words: list[object]) -> str:
        code, told = computer.run(words)
        if code:
            raise OSError(" ".join(told.split())[-500:] or f"exit code {code}")
        return told
    try:
        begin("folder")
        work.folder(computer.programs)
        _repair(computer)
        found = listing(computer)
        work.file(at.list, _written(Listing(SETUP, package.version, tuple(p for p in PARTS if p in (*wish.parts, *(found.parts if found else ()))), False)))
        if at.env.exists():
            _move(at.env, at.before)
            work.back.append((str(at.before), lambda: patiently(lambda: at.before.rename(at.env) and None)))
        begin("env")
        work.back.append((str(at.env), lambda: away(at.env)))
        ran([computer.python, "-I", "-X", "utf8", "-m", "venv", at.env])
        begin("package")
        with tempfile.TemporaryDirectory(prefix="kazproof-setup-", ignore_cleanup_errors=True) as place:  # A virus scanner can still hold the package, and that is no failure.
            wheel = Path(place, package.wheel)
            wheel.write_bytes(package.data)
            ran([at.python, "-I", "-X", "utf8", "-m", "pip", "install", "--no-index", "--no-deps", "--no-warn-script-location", wheel])
        begin("try")
        if package.version not in (told := ran([at.python, *STARTED[:2], "-X", "utf8", "-m", "kazproof", "--version"])):
            raise OSError(f"{told.strip()!r} instead of {package.version}")
        ran([at.python, *STARTED[:2], "-X", "utf8", "-c", f"import {MODULE}, kazproof.interfaces.window.server"])
        begin("keep")
        work.file(at.keep, package.whole)
        work.file(at.icon, package.icon)
        runs = Running(at.windowed, at.env / "Scripts/kazproof.exe", at.icon, at.keep)
        begin("menu")
        _link(computer, work, "menu", runs)
        begin("desktop")
        if wish.desktop:
            _link(computer, work, "desktop", runs)
        elif found and "desktop" in found.parts:
            work.file(at.links["desktop"], None) if ours(computer, at.links["desktop"]) else None
        begin("command")
        if wish.command:
            _command(computer, work, runs)
        elif found and "command" in found.parts:
            _undo_command(computer, work)
        begin("entry")
        work.file(at.former, None)  # The links do not lead there any more.
        _entry(computer, work, package)
        put(at.list, _written(Listing(SETUP, package.version, wish.parts, True)))
    except BaseException as problem:  # also Ctrl+C
        left = work.undo()
        if left:  # The next setup has to see that this folder is its own, and which version was the last good one.
            with suppress(OSError):
                put(at.list, _written(replace(listing(computer) or Listing(SETUP, package.version, PARTS), done=False)))
        if isinstance(problem, Refused) or not isinstance(problem, OSError):
            raise
        raise Failed(step, problem.strerror or problem, left) from problem
    try:
        away(at.before)
    except OSError:
        pass  # It is deleted at the next setup.
    tell("done")


def _undo_command(computer: Computer, work: Work) -> None:
    """Not wished any more. A later step can still fail, so this has a way back, too."""
    at, former = Layout(computer), computer.registry.read("Environment", "Path")

    def back() -> None:
        if former:
            computer.registry.write("Environment", "Path", *former)
            computer.announce()
    work.back.append(("Path", back))
    if at.command.is_file():
        work.file(at.command, None)
    _drop(computer, "command")


def _entry(computer: Computer, work: Work, package: Package) -> None:
    """KazProof in the list of installed apps of Windows, with the way to remove it.

    It starts the kept file as a double click does, because the Python of today may be gone by then. The file looks for another one."""
    at, former = Layout(computer), computer.registry.values(KEY)
    begin = f'"{black()}" /d /c ""{at.keep}"'
    size = sum(f.stat().st_size for f in at.root.rglob("*") if f.is_file()) // 1024

    def back() -> None:
        computer.registry.drop_key(KEY)
        for name, (value, kind) in (former or {}).items():
            computer.registry.write(KEY, name, value, kind)
    work.back.append(("Installed apps", back))
    for name, value, kind in (("DisplayName", NAME, TEXT), ("DisplayVersion", package.version, TEXT), ("DisplayIcon", str(at.icon), TEXT), ("InstallLocation", str(at.root), TEXT), ("EstimatedSize", size, NUMBER),
                              ("UninstallString", f'{begin} --remove"', TEXT), ("ModifyPath", f'{begin}"', TEXT), ("NoRepair", 1, NUMBER)):
        computer.registry.write(KEY, name, value, kind)


# Removing ------------------------------------------------------------------------------------

def removal(computer: Computer, settings: bool = False) -> dict[str, list[Line]]:
    """What would be deleted and what stays."""
    at, found = Layout(computer), listing(computer)
    if found is None:
        raise Refused("windows.nothing")
    there = [p for p in found.parts if present(computer, p)]
    goes = [("windows.gone.env", str(at.root)), *((f"windows.gone.{p}", str(at.links[p])) for p in ("menu", "desktop") if p in there)]
    goes += [("windows.gone.command", str(at.bin))] if "command" in there else []
    goes += [("windows.gone.entry", "")] if "entry" in there else []
    goes += [("windows.gone.settings", str(computer.settings))] if settings else []
    return {"goes": goes, "stays": [("windows.stays.projects", ""), *([] if settings else [("windows.stays.settings", str(computer.settings))]), ("windows.stays.python", "")]}


def remove(computer: Computer, settings: bool = False, tell: Tell = lambda step: None) -> list[str]:
    """Delete the parts of the list. Returns what could not be deleted, or is not ours. The entry in the installed apps goes last, so that a removal that did not end can be repeated."""
    if (found := listing(computer)) is None:
        raise Refused("windows.nothing")
    with _alone(computer) as only:
        return _remove(computer, found, settings, tell, only)


def _remove(computer: Computer, found: Listing, settings: bool, tell: Tell, only: Only) -> list[str]:
    at, left = Layout(computer), []

    def attempt(what: object, act: Callable[[], None]) -> None:
        try:
            act()
        except OSError as error:
            left.append(f"{what} ({error.strerror or error})")
    tell("env")
    if at.env.exists():
        away(at.gone)
        _move(at.env, at.gone)
    for folder in (at.gone, at.before):
        attempt(folder, lambda folder=folder: away(folder))
    tell("menu")
    for part in OPTIONAL:
        if part in found.parts:
            attempt(part, lambda part=part: _drop(computer, part))
    if settings:
        tell("settings")
        only.give_back()  # It holds one of these files.
        for name in FILES:
            path = computer.settings / name
            attempt(path, lambda path=path: away(path) if path.is_dir() else patiently(lambda: path.unlink(missing_ok=True)))
        attempt(computer.settings, lambda: _empty(computer.settings))
    if left:
        put(at.list, _written(replace(found, done=False)))
        return left
    tell("entry")
    attempt("entry", lambda: computer.registry.drop_key(KEY) if "entry" in found.parts else None)
    for path in (at.keep, at.former, at.icon, at.list):
        attempt(path, lambda path=path: path.unlink(missing_ok=True))
    attempt(at.root, lambda: _empty(at.root))
    if at.root.exists():
        left += [str(p) for p in sorted(at.root.iterdir())]
    if settings and computer.settings.exists():
        left += [str(p) for p in sorted(computer.settings.iterdir())]
    tell("done")
    return left


def known(package: Package | None, computer: Computer) -> Mapping[str, Any]:
    """For the first page of the setup: whether something is there, and which version."""
    found = listing(computer)
    return {"there": found is not None and found.way == SETUP and "env" in found.parts, "version": found.program if found else "", "new": package.version if package else "",
            "wish": Wish("desktop" in found.parts, "command" in found.parts) if found and found.way == SETUP and found.done else Wish()}
