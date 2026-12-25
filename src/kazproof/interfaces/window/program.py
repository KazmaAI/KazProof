"""KazProof as a program of this computer: a window of its own, one at a time, and no failure that nobody sees.

The Start menu runs this module with `pythonw`, which has no console. So a failure goes into a file of the settings folder and
into a box on the screen.

What others on this computer can see: the address of the page stands on the command line of the browser, and in the terminal of who asked for it there. Windows shows the command
line of a program only to the same account and to administrators, Linux shows it to everybody. For this reason no address
holds the key. It holds a word that works once, on a command line only for two minutes, and the page exchanges it for the key at
once (`Window.address` in `server.py`). Who reads it later has nothing, and who is faster than the page is noticed, because
the page then says that its address was used already. On Linux the server also sees which account asks, and refuses any other one.

The key itself is in the memory of the server, in the page, and in the folder `browser` of the settings, where the browser keeps
what a page stores. That folder belongs to this account. The key ends with the server.
"""
from __future__ import annotations

from collections.abc import Callable
from contextlib import redirect_stderr, redirect_stdout, suppress
import io
import json
import os
from pathlib import Path
import re
import sys
import time
import traceback
from typing import Any

from ...sources.programs import find
from .computer import APPS, Computer, settings

LOCK, NOTE, LOG, PROFILE = "window.lock", "running.json", "window.log", "browser"
TURN = "window.json.lock"  # Who holds it may change the settings, see `home.py`. It goes with the window, because the removal of an older version does not know it.
FILES = ("window.json", "window.json.unread", TURN, "backups.json", "agreed.json", "permissions", LOCK, NOTE, LOG, PROFILE)  # everything that the window keeps in its settings folder. The removal leaves any other file there.
IDLE = "5"  # minutes that the server waits for a page after the window was closed
COMING = 10.0  # seconds in which a browser usually shows its window
HERE = "127.0.0.1"
LARGE = 200_000  # bytes of the log, then it begins anew
MODULE = "kazproof.interfaces.window.program"
STARTED = ("-E", "-P", "-m", MODULE)  # neither variables of the computer nor files of the folder it was started in change what is loaded
CHOSEN = r"Software\Microsoft\Windows\Shell\Associations\UrlAssociations\http\UserChoice"
BROWSERS = {"chrome.exe": "Google/Chrome/Application/chrome.exe", "msedge.exe": "Microsoft/Edge/Application/msedge.exe"}
ELSEWHERE = ("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome", "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge")
QUIET = ("--no-first-run", "--no-default-browser-check", "--disable-sync", "--disable-background-networking", "--disable-component-update", "--disable-background-mode")


# Its own window ------------------------------------------------------------------------------

def browser(computer: Computer) -> Path | None:
    """An installed Chrome or Edge, first the one that this person uses. Other browsers cannot open a page as a window of its own."""
    if not computer.windows:
        found = [find(n) for n in ("google-chrome", "microsoft-edge", "chromium", "chromium-browser")]
        return next((Path(p) for p in (*found, *ELSEWHERE) if p and Path(p).is_file()), None)
    chosen = computer.registry.read(CHOSEN, "ProgId")
    names = sorted(BROWSERS, key=lambda n: n != ("chrome.exe" if chosen and "chrome" in str(chosen[0]).lower() else "msedge.exe"))
    for name in names:
        listed = [computer.registry.read(rf"{APPS}\{name}", "", everyone=e) for e in (False, True)]
        usual = [Path(root, BROWSERS[name]) for v in ("LOCALAPPDATA", "ProgramFiles", "ProgramFiles(x86)") if (root := computer.environ.get(v))]
        for path in (*(Path(str(x[0]).strip('"')) for x in listed if x), *usual):
            if path.name.lower() == name and path.is_file():
                return path
    return None


STATE = "Local State"  # where Chrome and Edge keep what holds for a whole profile


def prepare(profile: Path) -> None:
    """Keep the browser from signing in to Windows with an empty password.

    On Windows, Chrome and Edge find out whether the account has an empty password by signing in with one. They do it for a profile
    that does not say when that was looked at, so for every new one. Windows counts it as a wrong password, and enough of them in a
    short time lock the account. A profile that names the moment is not asked again until the password changes. So a new profile
    names it before the browser starts: the account is taken to have a password, which is the careful answer.
    """
    told = profile / STATE
    try:
        held = json.loads(told.read_bytes()) if told.is_file() else {}
    except ValueError:
        return  # Somebody else wrote it. The browser decides what to make of it.
    about = held.setdefault("password_manager", {}) if isinstance(held, dict) else None
    if not isinstance(about, dict) or "os_password_last_changed" in about:
        return
    about.update(os_password_blank=False, os_password_last_changed=str(int((time.time() + 11644473600) * 1_000_000)))  # microseconds since 1601, as the browser counts
    profile.mkdir(parents=True, exist_ok=True)
    told.write_text(json.dumps(held), encoding="utf-8")


def own_window(computer: Computer, address: str) -> int | None:
    """Open the address as a window without tabs, and return the number of the program. None if no browser here can do that."""
    found = browser(computer)
    if found is None:
        return None
    try:
        prepare(computer.settings / PROFILE)
        return computer.start([found, f"--app={address}", f"--user-data-dir={computer.settings / PROFILE}", "--window-size=1280,860", *QUIET])
    except OSError:
        return None


def bring_forward(numbers: list[int]) -> bool:
    """Show the open window of one of these browser programs, and say whether there is one. Its title has to fit as well, because a number can belong to another program by now."""
    return bool(numbers) and to_front(lambda owner, title, kind: owner in numbers and ("KazProof" in title or title.startswith(HERE)))  # The address is its title until the page has come.


def to_front(fits: Callable[[int, str, str], bool]) -> bool:
    """Show the first window whose program, title and class of Windows fit, and say whether there is one."""
    if os.name != "nt":
        return False
    import ctypes
    from ctypes import wintypes
    user, found = ctypes.windll.user32, []

    def look(window: int, _: int) -> bool:
        owner, title, kind = wintypes.DWORD(), ctypes.create_unicode_buffer(512), ctypes.create_unicode_buffer(256)
        user.GetWindowThreadProcessId(wintypes.HWND(window), ctypes.byref(owner))
        if user.IsWindowVisible(wintypes.HWND(window)):
            user.GetWindowTextW(wintypes.HWND(window), title, 512)
            user.GetClassNameW(wintypes.HWND(window), kind, 256)
            if fits(owner.value, title.value, kind.value):
                found.append(window)
        return not found
    user.EnumWindows(ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)(look), 0)
    if not found:
        return False
    window = wintypes.HWND(found[0])
    if user.IsIconic(window):
        user.ShowWindow(window, 9)
    if not user.SetForegroundWindow(window):  # Windows allows it only to a program that a click has started.
        user.SwitchToThisWindow(window, True)
    return True


def forward(place: Path) -> bool:
    """The open window for a second start. A person who clicks twice is faster than a browser, so a window that was just begun is waited for."""
    while True:
        facts = noted(place)
        if bring_forward(facts.get("browsers", [])):
            return True
        if not 0 <= time.time() - facts.get("opened", 0) < COMING:
            return False
        time.sleep(0.2)


# One at a time -------------------------------------------------------------------------------

class Only:
    """Held by the one window of a settings folder. The system lets go of it when the program ends in any way, so an old one can never be in the way."""

    def __init__(self, place: Path):
        self.path, self.handle = place / LOCK, -1

    def take(self) -> bool:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        handle = os.open(self.path, os.O_RDWR | os.O_CREAT, 0o600)
        try:
            if os.name == "nt":
                import msvcrt
                msvcrt.locking(handle, msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            os.close(handle)
            return False
        self.handle = handle
        return True

    def give_back(self) -> None:
        if self.handle >= 0:
            for name in (NOTE, TURN):
                with suppress(OSError):  # Another program can hold it for a moment. The next window writes both anew.
                    (self.path.parent / name).unlink(missing_ok=True)
            os.close(self.handle)
            self.handle = -1


def note(place: Path, **facts: Any) -> None:
    """Where the window can be found, for a second start. Only this account can read it, and whoever answers at the port has to prove that it knows the secret."""
    from ...storage.blobs import write_atomic
    write_atomic(place / NOTE, json.dumps(facts).encode("utf-8"))


def noted(place: Path) -> dict[str, Any]:
    try:
        found = json.loads((place / NOTE).read_text(encoding="utf-8"))
    except (OSError, ValueError, RecursionError):
        return {}
    numbers = found.get("browsers", []) if isinstance(found, dict) else None
    fits = isinstance(numbers, list) and all(type(n) is int for n in numbers) and type(found.get("port")) is int and 0 < found["port"] < 65536 and isinstance(found.get("secret"), str) and type(found.get("opened", 0)) in (int, float)
    return found if fits else {}


def running(place: Path, ask: Any, project: str = "", *, seconds: float = 10.0) -> tuple[str, dict[str, Any]] | None:
    """The address of the window that is open already, and its note. The other one may still be starting, so this waits a little."""
    until = time.monotonic() + seconds
    while True:
        if (found := noted(place)) and (address := ask(found["port"], found["secret"], project)):
            return address, found
        if time.monotonic() > until:
            return None
        time.sleep(0.2)


# Without a console ---------------------------------------------------------------------------

BOX = {"en": ("KazProof had to end", "{first}\n\nYour projects and everything that was stored are kept.\n\nThe words of the program:\n{reason}\n\nIf this happens again, this file says more:\n{file}"),
       "ar": ("توقف KazProof", "{first}\n\nتبقى مشاريعك وكل ما حُفظ.\n\nرسالة KazProof، بالإنجليزية:\n{reason}\n\nإذا تكرر ذلك فتجد التفاصيل في هذا الملف:\n{file}")}
# What the box says first: how a sentence of `cli.py` begins, and the same with what to do in both languages. It stands here because the rest of the program may be what is broken.
KNOWN = (("no browser could be started", "KazProof found no browser that it can open. Install Chrome or Edge, then start KazProof again.", "لم يجد KazProof متصفحًا يمكنه فتحه. ثبّت Chrome أو Edge ثم شغّل KazProof من جديد."),
         ("KazProof runs already and gives no answer", "KazProof runs already and gives no answer. Wait two minutes, then start it again. If that does not help, sign out of Windows and in again.",
          "يعمل KazProof من قبل ولا يستجيب. انتظر دقيقتين ثم شغّله من جديد. إذا لم ينفع ذلك فسجّل الخروج من Windows ثم سجّل الدخول من جديد."),
         ("the window could not be opened", "KazProof could not open its window, because Windows did not let it open something that it needs. Start KazProof again.", "تعذّر على KazProof فتح نافذته، لأن Windows لم يسمح له بفتح شيء يحتاج إليه. شغّل KazProof من جديد."))
PART = ("A part of KazProof is missing or damaged. Open its setup file and install it again.", "جزء من KazProof مفقود أو تالف. افتح ملف تثبيته وثبّته من جديد.")
DEFECT = ("KazProof found a mistake in itself and could not go on. Start KazProof again.", "وجد KazProof خطأً في نفسه وتعذّر عليه المتابعة. شغّل KazProof من جديد.")
OTHER = ("KazProof could not start. Start it again.", "تعذّر بدء KazProof. شغّله من جديد.")


def box(title: str, text: str) -> None:
    if os.name != "nt":
        return
    import ctypes
    ctypes.windll.user32.MessageBoxW(None, text, title, 0x10 | 0x10000 | (0x180000 if title == BOX["ar"][0] else 0))  # an error, in front, and from right to left


def told(language: str, reason: str, file: Path, problem: BaseException | None = None) -> tuple[str, str]:
    """Title and text of the box. The words of the program and the path run from left to right, also between Arabic lines."""
    known = None if problem else next((x[1:] for x in KNOWN if reason.startswith(x[0])), None)
    said = PART if isinstance(problem, ImportError) else DEFECT if isinstance(problem, Exception) else known or OTHER

    def own(text: str) -> str:
        return "\n".join(f"\u202a{x}\u202c" for x in text.splitlines() if x.strip()) if language == "ar" else text
    # Where Windows breaks a long path, the next line begins with its sign between two folders, and in Arabic that sign jumps to the other end. So the break comes after the sign.
    path = re.sub(r"(.{1,45}\\)(?=.)", r"\1\n", str(file)) if language == "ar" and len(str(file)) > 50 else str(file)
    title, text = BOX[language]
    if known and language == "en" and "(" not in reason:  # The same sentence twice. In brackets stand the words of Windows, which say more.
        text = text.replace("The words of the program:\n{reason}\n\n", "")
    return title, text.format(first=said[language == "ar"], reason=own(reason[-600:]), file=own(path))


class Log(io.TextIOBase):
    """The error output of a program without a console. A disk that is full must not end it."""

    def __init__(self, path: Path):
        self.path, self.said = path, ""
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            if path.is_file() and path.stat().st_size > LARGE:
                path.unlink()
        except OSError:
            pass

    def writable(self) -> bool:
        return True

    def write(self, text: str) -> int:
        self.said = (self.said + text)[-4000:]
        try:
            with open(self.path, "a", encoding="utf-8", errors="replace") as file:
                file.write(text)
        except OSError:
            pass
        return len(text)


def language(place: Path) -> str:
    """The language of the window, read without the rest of the program because that may be what is broken."""
    try:
        chosen = json.loads((place / "window.json").read_text(encoding="utf-8"))["language"]
    except (OSError, ValueError, KeyError, TypeError, RecursionError):
        chosen = ""
    if chosen in BOX:
        return chosen
    try:
        import ctypes
        return "ar" if ctypes.windll.kernel32.GetUserDefaultUILanguage() & 0x3FF == 1 else "en"
    except (AttributeError, OSError):
        return "en"


def main(argv: list[str] | None = None, *, tell: Any = box) -> int:
    """What the Start menu starts. The same as `kazproof app --window`, for somebody who sees no console."""
    place, log, failure = settings(), Log(settings() / LOG), None
    with open(os.devnull, "w", encoding="utf-8") as nowhere, redirect_stdout(nowhere), redirect_stderr(log):  # The usual output could name an address that opens the window. It gets into no file.
        try:
            from .. import cli
            code = cli.main(["app", "--window", "--idle", IDLE, *(sys.argv[1:] if argv is None else argv)])
            reason = log.said.strip().removeprefix("kazproof: ") or f"exit code {code}"
        except (Exception, SystemExit) as problem:  # A part of the program is missing, or it has a defect. Nobody would ever know.
            code, failure, reason = 4, problem, f"{type(problem).__name__}: {problem}"
            log.write(traceback.format_exc())
        if code:
            log.write(f"ended with {code} at {time.strftime('%Y-%m-%d %H:%M:%S')}\n")
            tell(*told(language(place), reason, log.path, failure))
    return code


if __name__ == "__main__":
    raise SystemExit(main())
