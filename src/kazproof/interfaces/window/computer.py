"""The places of this computer that the setup and the window use: folders, registry, shell links and other programs.

Everything is reached through one object, `Computer`, so a test hands over folders of its own and never touches the Start menu of
the person who runs it. Only the standard library is used and nothing of the rest of KazProof, because the setup file carries this
module without the program. Every system can import it. Only Windows can do what it describes.
"""
from __future__ import annotations

from collections.abc import Callable, Iterator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, field
import os
from pathlib import Path
import subprocess
import sys
from typing import Any

from ...sources.programs import HIDDEN, unseen

TEXT, EXPANDED, NUMBER = 1, 2, 4  # kinds of registry values, with the numbers of Windows
SHELL = r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders"
APPS = r"Software\Microsoft\Windows\CurrentVersion\App Paths"
Read = tuple[Any, int]


class Registry:
    """The part that belongs to this account. What belongs to everybody is only read."""

    @staticmethod
    def _root(everyone: bool) -> int:
        import winreg
        return winreg.HKEY_LOCAL_MACHINE if everyone else winreg.HKEY_CURRENT_USER

    def read(self, key: str, name: str, *, everyone: bool = False) -> Read | None:
        import winreg
        try:
            with winreg.OpenKey(self._root(everyone), key) as opened:
                return winreg.QueryValueEx(opened, name)
        except OSError:
            return None

    def values(self, key: str) -> dict[str, Read] | None:
        """All values of a key of this account, or None if there is no such key."""
        import winreg
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key) as opened:
                return {name: (value, kind) for name, value, kind in (winreg.EnumValue(opened, n) for n in range(winreg.QueryInfoKey(opened)[1]))}
        except FileNotFoundError:
            return None

    def write(self, key: str, name: str, value: Any, kind: int) -> None:
        import winreg
        with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, key, 0, winreg.KEY_SET_VALUE) as opened:
            winreg.SetValueEx(opened, name, 0, kind, value)

    def drop(self, key: str, name: str) -> None:
        import winreg
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key, 0, winreg.KEY_SET_VALUE) as opened:
                winreg.DeleteValue(opened, name)
        except FileNotFoundError:
            pass

    def drop_key(self, key: str) -> None:
        """Windows refuses this for a key that has others below it, and that is right: they are not ours."""
        import winreg
        try:
            winreg.DeleteKey(winreg.HKEY_CURRENT_USER, key)
        except FileNotFoundError:
            pass


# Shell links ---------------------------------------------------------------------------------

@contextmanager
def _link() -> Iterator[tuple[Callable[..., None], Callable[..., None]]]:
    """The object of Windows for one link: a caller for its properties and one for its file. No other program is started for it."""
    import ctypes
    from ctypes import wintypes
    ole = ctypes.OleDLL("ole32")

    class Guid(ctypes.Structure):
        _fields_ = [("a", wintypes.DWORD), ("b", wintypes.WORD), ("c", wintypes.WORD), ("d", ctypes.c_ubyte * 8)]

    def guid(text: str) -> Guid:
        made = Guid()
        ole.CLSIDFromString(ctypes.c_wchar_p(text), ctypes.byref(made))
        return made

    def caller(thing: ctypes.c_void_p) -> Callable[..., None]:
        table = ctypes.cast(ctypes.cast(thing, ctypes.POINTER(ctypes.c_void_p))[0], ctypes.POINTER(ctypes.c_void_p))

        def call(number: int, *given: Any) -> None:
            kinds = [type(x) if isinstance(x, ctypes._SimpleCData) else ctypes.c_void_p for x in given]
            ctypes.WINFUNCTYPE(ctypes.HRESULT, ctypes.c_void_p, *kinds)(table[number])(thing, *(x if isinstance(x, ctypes._SimpleCData) else ctypes.cast(x, ctypes.c_void_p) for x in given))
        return call

    def release(thing: ctypes.c_void_p) -> None:
        table = ctypes.cast(ctypes.cast(thing, ctypes.POINTER(ctypes.c_void_p))[0], ctypes.POINTER(ctypes.c_void_p))
        ctypes.WINFUNCTYPE(ctypes.c_ulong, ctypes.c_void_p)(table[2])(thing)
    try:
        ole.CoInitializeEx(None, 2)
        begun = True
    except OSError:  # This thread uses it already, in another way.
        begun = False
    link, file = ctypes.c_void_p(), ctypes.c_void_p()
    try:
        ole.CoCreateInstance(ctypes.byref(guid("{00021401-0000-0000-C000-000000000046}")), None, 1, ctypes.byref(guid("{000214F9-0000-0000-C000-000000000046}")), ctypes.byref(link))
        caller(link)(0, ctypes.byref(guid("{0000010B-0000-0000-C000-000000000046}")), ctypes.byref(file))
        yield caller(link), caller(file)
    finally:
        for thing in (file, link):
            if thing:
                release(thing)
        if begun:
            ole.CoUninitialize()


def write_link(path: Path, target: Path, arguments: str, icon: Path, about: str) -> None:
    import ctypes
    with _link() as (link, file):
        for number, text in ((20, str(target)), (11, arguments), (9, str(target.parent)), (7, about)):
            link(number, ctypes.c_wchar_p(text))
        if target.name.lower() == "cmd.exe":
            link(15, ctypes.c_int(7))  # Its black window stays small and never comes to the front.
        link(17, ctypes.c_wchar_p(str(icon)), ctypes.c_int(0))
        path.parent.mkdir(parents=True, exist_ok=True)
        file(6, ctypes.c_wchar_p(str(path)), ctypes.c_int(1))


def read_link(path: Path) -> tuple[str, str]:
    """Target and arguments. What cannot be read as a link points nowhere."""
    import ctypes
    try:
        with _link() as (link, file):
            file(5, ctypes.c_wchar_p(str(path)), ctypes.c_uint(0))
            target, arguments = ctypes.create_unicode_buffer(32768), ctypes.create_unicode_buffer(32768)
            link(3, target, ctypes.c_int(32768), ctypes.c_void_p(), ctypes.c_uint(4))
            link(10, arguments, ctypes.c_int(32768))
            return target.value, arguments.value
    except OSError:
        return "", ""


# Other programs ------------------------------------------------------------------------------

def surroundings(environ: Mapping[str, str] = os.environ) -> dict[str, str]:
    """Without the settings that could send pip to another place, or give a Python the modules of another one."""
    return {**{k: v for k, v in environ.items() if not k.upper().startswith(("PIP_", "PYTHON", "VIRTUAL_ENV"))},
            "PIP_NO_INDEX": "1", "PIP_CONFIG_FILE": os.devnull, "PIP_DISABLE_PIP_VERSION_CHECK": "1", "PIP_NO_CACHE_DIR": "1", "PYTHONUTF8": "1"}


def run(words: Sequence[object], *, seconds: float = 900) -> tuple[int, str]:
    """The exit code and everything that was said. Without a console window, and without an input that it could wait for."""
    try:
        done = subprocess.run([str(w) for w in words], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=seconds, env=surroundings(), creationflags=HIDDEN)
        return done.returncode, done.stdout.decode("utf-8", "replace").replace("\r\n", "\n")
    except subprocess.TimeoutExpired:
        return 1, f"no answer after {seconds:.0f} s"
    except OSError as error:
        return 1, str(error)


def start(words: Sequence[object]) -> int:
    """Begin a program that goes on by itself, and return its number."""
    return subprocess.Popen([str(w) for w in words], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, close_fds=True, start_new_session=os.name != "nt", creationflags=unseen()).pid


def announce() -> None:
    """Tell the running programs that the Path has changed, so that a new terminal knows it. A program that does not answer is not waited for."""
    import ctypes
    ctypes.windll.user32.SendMessageTimeoutW(0xFFFF, 0x1A, 0, ctypes.c_wchar_p("Environment"), 2, 1000, None)


def accounts() -> tuple[str, str]:
    """The name of the account that this program runs in, and of the one that is signed in at this screen. The second one is empty for a service, and both are if Windows does not tell."""
    if os.name != "nt":
        return "", ""
    import ctypes
    from ctypes import wintypes
    own, size = ctypes.create_unicode_buffer(257), wintypes.DWORD(257)
    if not ctypes.windll.advapi32.GetUserNameW(own, ctypes.byref(size)):
        return "", ""
    sessions, held = ctypes.windll.wtsapi32, ctypes.c_wchar_p()
    if not sessions.WTSQuerySessionInformationW(None, wintypes.DWORD(0xFFFFFFFF), 5, ctypes.byref(held), ctypes.byref(size)):  # this session, its name of the user
        return own.value, ""
    try:
        return own.value, held.value or ""
    finally:
        sessions.WTSFreeMemory(held)


@dataclass
class Computer:
    programs: Path  # the folder of the setup
    menu: Path  # programs of the Start menu
    desktop: Path
    settings: Path  # of the window
    python: Path  # the Python that a private environment is made from, not the environment that may be running
    registry: Any = field(default_factory=Registry)
    run: Callable[..., tuple[int, str]] = run
    start: Callable[[Sequence[object]], int] = start
    link: Callable[[Path, Path, str, Path, str], None] = write_link
    read_link: Callable[[Path], tuple[str, str]] = read_link
    announce: Callable[[], None] = announce
    accounts: Callable[[], tuple[str, str]] = accounts
    environ: Mapping[str, str] = field(default_factory=lambda: os.environ)
    windows: bool = os.name == "nt"


def settings(environ: Mapping[str, str] = os.environ, platform: str = sys.platform) -> Path:
    """The usual place of the system for settings, or the one that KAZPROOF_HOME names."""
    if named := environ.get("KAZPROOF_HOME"):
        return Path(named)
    if platform == "win32":
        return Path(environ.get("LOCALAPPDATA") or Path.home() / "AppData/Local") / "KazProof"
    if platform == "darwin":
        return Path.home() / "Library/Application Support/KazProof"
    return Path(environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "kazproof"


def here() -> Computer:
    """This computer. A desktop that was moved to a cloud folder is found where it is now."""
    registry, home = Registry(), Path.home()

    def place(name: str, usual: Path) -> Path:
        found = registry.read(SHELL, name) if os.name == "nt" else None
        return Path(os.path.expandvars(found[0])) if found and isinstance(found[0], str) and found[0] else usual
    local = Path(os.environ.get("LOCALAPPDATA") or home / "AppData/Local")
    roaming = Path(os.environ.get("APPDATA") or home / "AppData/Roaming")
    base = Path(sys.base_prefix) / "python.exe"
    return Computer(local / "Programs" / "KazProof", place("Programs", roaming / "Microsoft/Windows/Start Menu/Programs"), place("Desktop", home / "Desktop"), settings(),
                    base if base.is_file() else Path(getattr(sys, "_base_executable", "") or sys.executable), registry)
