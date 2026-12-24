"""A Windows computer that does not exist: folders below the test, a registry in memory, links that are small files. And a desktop that nobody sees, for real windows."""
from __future__ import annotations

import base64
from collections.abc import Callable, Mapping
import ctypes
import gc
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import threading
import time
from typing import Any

import kazproof
from kazproof.interfaces.window.computer import EXPANDED, Computer

ROOT = Path(__file__).resolve().parents[2]
PACKAGE = f"kazproof-{kazproof.__version__}-py3-none-any.whl"
PATH = r"C:\Old;%USERPROFILE%\tools;C:\Two Words"


class Registry:
    def __init__(self, given: Mapping[tuple[str, str], tuple[Any, int]] | None = None, everyone: Mapping[tuple[str, str], tuple[Any, int]] | None = None):
        self.held = dict(given if given is not None else {("Environment", "Path"): (PATH, EXPANDED)})
        self.everyone = dict(everyone or {})
        self.fails = ""  # a name that cannot be written the next time

    def read(self, key, name, *, everyone=False):
        return (self.everyone if everyone else self.held).get((key, name))

    def values(self, key):
        return {name: value for (at, name), value in self.held.items() if at == key} or None

    def write(self, key, name, value, kind):
        if name == self.fails:
            self.fails = ""
            raise PermissionError(13, "refused by the registry", name)
        self.held[key, name] = (value, kind)

    def drop(self, key, name):
        self.held.pop((key, name), None)

    def drop_key(self, key):
        for one in [x for x in self.held if x[0] == key]:
            del self.held[one]


class Stand:
    """`Stand(base).computer` does what the setup asks for, in its own folders. `fails` is a word of the command that goes wrong."""

    def __init__(self, base: Path, *, fails: str = "", says: str = "", windows: bool = True, real: bool = False, **places: Any):
        self.base, self.fails, self.says = base, fails, says
        self.ran: list[list[str]] = []
        self.started: list[list[str]] = []
        self.told = 0
        self.broken_link = ""
        self.registry = Registry()
        for name in ("menu", "desktop", "settings"):
            (base / name).mkdir(parents=True, exist_ok=True)
        python = Path(sys.base_prefix) / "python.exe" if real else base / "Python" / "python.exe"
        self.computer = Computer(base / "Programs" / "KazProof", base / "menu", base / "desktop", base / "settings", python, self.registry, start=self.start, announce=self.announce, windows=windows,
                                 **({} if real else {"run": self.run, "link": self.link, "read_link": self.read_link, "environ": {}, "accounts": lambda: ("Kim", "Kim")}), **places)

    def run(self, words, **_):
        words = [str(w) for w in words]
        self.ran.append(words)
        if self.fails and any(self.fails in w for w in words[1:]):
            return 1, f"stand-in: {self.fails} did not work"
        if "venv" in words:
            for name in ("python.exe", "pythonw.exe"):
                put(Path(words[-1], "Scripts", name), name.encode())
        if "install" in words:
            put(Path(words[0]).with_name("kazproof.exe"), Path(words[-1]).read_bytes()[:40])
        return 0, (self.says or f"kazproof {kazproof.__version__}") if "--version" in words else ""

    def start(self, words):
        self.started.append([str(w) for w in words])
        return 4000 + len(self.started)

    def announce(self):
        self.told += 1

    def link(self, path, target, arguments, icon, about):
        if path.parent.name == self.broken_link:
            raise PermissionError(13, "refused by the shell", str(path))
        put(path, json.dumps([str(target), arguments, str(icon), about]).encode())

    @staticmethod
    def read_link(path):
        try:
            return tuple(json.loads(path.read_bytes())[:2])
        except ValueError:
            return "", ""

    def everything(self) -> dict[str, Any]:
        """All files with their bytes, all folders, and the registry."""
        return {**{p.relative_to(self.base).as_posix(): p.read_bytes() if p.is_file() else None for p in sorted(self.base.rglob("*"))}, "registry": dict(self.registry.held)}


def put(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)


def wheel(more: bytes = b"") -> bytes:
    """The package of the working tree, made by hand. pip installs it like a real one."""
    from release import archive
    members = {p.relative_to(ROOT / "src").as_posix(): p.read_bytes() for p in (ROOT / "src/kazproof").rglob("*") if p.is_file() and "__pycache__" not in p.parts}
    members["kazproof/__init__.py"] += more
    about = f"kazproof-{kazproof.__version__}.dist-info/"
    members[about + "METADATA"] = f"Metadata-Version: 2.1\nName: kazproof\nVersion: {kazproof.__version__}\nRequires-Python: >=3.11\n".encode()
    members[about + "WHEEL"] = b"Wheel-Version: 1.0\nGenerator: test\nRoot-Is-Purelib: true\nTag: py3-none-any\n"
    members[about + "entry_points.txt"] = b"[console_scripts]\nkazproof = kazproof.interfaces.cli:main\n"
    lines = "".join(f"{n},sha256={base64.urlsafe_b64encode(hashlib.sha256(d).digest()).rstrip(b'=').decode()},{len(d)}\n" for n, d in members.items())
    members[about + "RECORD"] = f"{lines}{about}RECORD,,\n".encode()
    return archive(members, 1_700_000_000)


# A desktop that nobody sees --------------------------------------------------------------------

HIDDEN = f"kazproof-tests-{os.getpid()}"  # one for each run, so that no test finds the window of another


def _desktop() -> ctypes.c_void_p:
    user = ctypes.windll.user32
    user.CreateDesktopW.restype = ctypes.c_void_p
    return ctypes.c_void_p(user.CreateDesktopW(HIDDEN, None, None, 0, 0x10000000, None))


def unseen(work: Callable[[], Any]) -> Any:
    """Run this in a thread whose windows are drawn where nobody sees them."""
    found: list[Any] = []

    def run() -> None:
        try:
            assert ctypes.windll.user32.SetThreadDesktop(_desktop()), "no desktop"
            found.append((True, work()))
        except BaseException as problem:  # noqa: BLE001 - raised again below
            found.append((False, problem))
        gc.collect()  # Tk wants its things back in the thread that made them.
    thread = threading.Thread(target=run)
    thread.start()
    thread.join(240)
    good, value = found[0]
    if not good:
        raise value
    return value


class Unseen:
    """A program whose windows, and those of the programs it starts, are on that desktop."""

    def __init__(self, words: list[Any], env: Mapping[str, str]):
        from ctypes import wintypes as w

        class Begin(ctypes.Structure):
            _fields_ = [("size", w.DWORD), ("a", w.LPWSTR), ("desktop", w.LPWSTR), ("title", w.LPWSTR), *((n, w.DWORD) for n in "bcdefghi"), ("show", w.WORD), ("j", w.WORD), ("k", ctypes.c_void_p), ("l", w.HANDLE), ("m", w.HANDLE), ("n", w.HANDLE)]

        class Made(ctypes.Structure):
            _fields_ = [("process", w.HANDLE), ("thread", w.HANDLE), ("number", w.DWORD), ("other", w.DWORD)]
        self.desktop, self.kernel, self.made = _desktop(), ctypes.windll.kernel32, Made()
        block = ctypes.create_unicode_buffer("".join(f"{k}={v}\0" for k, v in sorted(env.items(), key=lambda x: x[0].upper())) + "\0")
        begin = Begin(size=ctypes.sizeof(Begin), desktop=f"WinSta0\\{HIDDEN}")
        if not self.kernel.CreateProcessW(None, ctypes.create_unicode_buffer(subprocess.list2cmdline(map(str, words))), None, None, False, 0x08000400, block, None, ctypes.byref(begin), ctypes.byref(self.made)):
            raise ctypes.WinError()

    def ended(self, seconds: float = 0) -> int | None:
        """The exit code, or None if it still runs after this time."""
        handle, code = ctypes.c_void_p(self.made.process), ctypes.c_ulong()
        if self.kernel.WaitForSingleObject(handle, int(seconds * 1000)):
            return None
        self.kernel.GetExitCodeProcess(handle, ctypes.byref(code))
        return code.value

    def stop(self) -> None:
        if self.ended() is None:
            stop(self.made.number)

    def close(self, window: int) -> None:
        """As with the cross of the window."""
        ctypes.windll.user32.PostMessageW(ctypes.c_void_p(window), 0x112, 0xF060, 0)

    def windows(self) -> list[tuple[int, str, int]]:
        """Number of the program, title and handle of each visible window on this desktop."""
        from ctypes import wintypes as w
        user, found = ctypes.windll.user32, []

        def look(window: int, _: int) -> bool:
            title, owner = ctypes.create_unicode_buffer(300), w.DWORD()
            user.GetWindowTextW(w.HWND(window), title, 300)
            user.GetWindowThreadProcessId(w.HWND(window), ctypes.byref(owner))
            if user.IsWindowVisible(w.HWND(window)) and title.value:
                found.append((owner.value, title.value, window))
            return True
        user.EnumDesktopWindows(self.desktop, ctypes.WINFUNCTYPE(w.BOOL, w.HWND, w.LPARAM)(look), 0)
        return found


def stop(number: int) -> None:
    """End this program and what it started."""
    subprocess.run(["taskkill", "/PID", str(number), "/T", "/F"], capture_output=True, creationflags=0x08000000)


def until(ready: Callable[[], Any], seconds: float = 30) -> Any:
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if found := ready():
            return found
        time.sleep(0.05)
    raise AssertionError("this never happened")


def surroundings(**more: str) -> dict[str, str]:
    return {**{k: v for k, v in os.environ.items() if not k.upper().startswith("PYTHON")}, **more}
