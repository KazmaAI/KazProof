"""Files and folders that only live while something is written, and what a program that was killed left of them.

Every program that makes one holds a small file among the temporary files of this account until it ends. The system lets go of it
however the program ends. The name of what it makes names that file, so the next program can tell a leftover from work in progress.
The file also says in which other folders something is half finished, because nobody else may know them, such as the one for a first backup.
Without such a file, for example for work of an earlier release or of another computer, only time tells it.
"""
from __future__ import annotations

import atexit
from contextlib import suppress
import os
from pathlib import Path
import re
import secrets
import shutil
import stat
import tempfile
import threading
import time

NOTED = 1 << 16  # bytes that are read of what such a file tells
OLD = 86400  # seconds after which nobody is at work on something half finished any more
LONG = 7 * OLD  # the same for the folder of a window, which can stay open for days
ALIVE = "kazproof-alive-"  # begins the name of the file that says that a program is still there
RUNS = ("ask", "connect", "place", "read")  # Another program was started in such a folder, and it can outlive the one that started it. So only time tells here.
KINDS = (*RUNS, "change", "setup", "window")  # folders among the temporary files
BESIDE = ("backup", "init", "restore")  # folders beside what they become
_ENDS = r"(?:(?P<maker>[0-9a-f]{8})-)?[a-z0-9_]{8}"
_FOLDER = re.compile(rf"kazproof-(?P<kind>{'|'.join(KINDS)})-{_ENDS}")
_BESIDE = re.compile(rf"\.kazproof-(?P<kind>{'|'.join(BESIDE)})-{_ENDS}")
_FILE = re.compile(rf"\.kazproof-(?P<kind>tmp)-{_ENDS}")
_FORMER = re.compile(r"\.tmp-[a-z0-9_]{8}")  # what earlier releases called such a file. Other programs use this name as well, so it only counts in a folder that is ours alone.
_HELD = re.compile(rf"{ALIVE}(?P<maker>[0-9a-f]{{8}})")
_INSIDE = re.compile(r"kazproof\.sqlite3(-journal|-wal|-shm)?|blobs|backups|running|views|state|backup\.json|\.gitignore|\.tmp-.*|\.kazproof-tmp-.*")  # all that such a folder beside a state can hold

_guard = threading.Lock()
_mine: tuple[int, str, int] | None = None  # the process, its word and its handle
_looked: set[str] = set()
_told: set[str] = set()  # folders that stand in the file of this program


def seize(handle: int) -> bool:
    """Hold this file, unless another program does. The system lets go of it when the handle closes or the program ends."""
    try:
        if os.name == "nt":
            import msvcrt
            msvcrt.locking(handle, msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        return False
    return True


# Making ------------------------------------------------------------------------------------------

def _maker() -> str:
    """The word of this program, or nothing if no file can be held here."""
    global _mine
    with _guard:
        if _mine is None or _mine[0] != os.getpid():
            _mine = (os.getpid(), *_begin())
            _told.clear()
        return _mine[1]


def _begin() -> tuple[str, int]:
    for _ in range(5):
        word = secrets.token_hex(4)
        path = _held(word)
        try:
            handle = os.open(path, os.O_RDWR | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0), 0o600)
        except FileExistsError:
            continue
        except OSError:
            break
        with suppress(OSError):
            if seize(handle) and os.path.samestat(os.fstat(handle), os.stat(path)):  # Somebody who cleans could have taken it for an old one in between.
                atexit.register(_end, handle, path, os.getpid())
                return word, handle
        os.close(handle)
    return "", -1


def _end(handle: int, path: Path, process: int) -> None:
    if os.getpid() == process:
        with suppress(OSError):
            os.close(handle)
            path.unlink()


def _held(word: str) -> Path:
    return Path(tempfile.gettempdir()) / f"{ALIVE}{word}"


def _prefix(kind: str) -> str:
    return f"kazproof-{kind}-{word}-" if (word := _maker()) else f"kazproof-{kind}-"


def begins(kind: str) -> str:
    """How the name of a new folder among the temporary files begins. Whoever makes one first removes what others left there."""
    clear_temporary(once=True)
    return _prefix(kind)


def folder(kind: str) -> Path:
    """An empty folder among the temporary files."""
    return Path(tempfile.mkdtemp(prefix=begins(kind)))


def folder_beside(place: Path, kind: str) -> Path:
    """An empty folder in this place, on the same disk, so that it can take its final name in one step."""
    clear(place)
    prefix = "." + _prefix(kind)
    _tell(place)
    return Path(tempfile.mkdtemp(dir=place, prefix=prefix))


def _tell(place: Path) -> None:
    """Write into the file of this program where it is at work. It is only a help for whoever cleans up."""
    with _guard, suppress(OSError, ValueError):
        known = os.path.abspath(place)
        if _mine is not None and _mine[2] >= 0 and known not in _told and "\n" not in known:
            os.lseek(_mine[2], 0, os.SEEK_END)
            os.write(_mine[2], f"\n{known}\n".encode("utf-8"))
            _told.add(known)


def file_beside(path: Path) -> tuple[int, Path]:
    """An empty file that will take the place of another one."""
    clear(path.parent, once=True)
    handle, name = tempfile.mkstemp(dir=path.parent, prefix="." + _prefix("tmp"))
    return handle, Path(name)


# Removing ----------------------------------------------------------------------------------------

def _ended(word: str) -> bool | None:
    """Whether the program with this word is gone. Nothing if this computer cannot say."""
    if _mine is not None and _mine[0] == os.getpid() and word == _mine[1]:
        return False
    try:
        handle = os.open(_held(word), os.O_RDWR | getattr(os, "O_NOFOLLOW", 0))
    except OSError:
        return None
    try:
        return seize(handle)
    finally:
        os.close(handle)


def _places(word: str) -> list[Path]:
    """Where the program with this word was at work, if it is gone."""
    if _mine is not None and _mine[0] == os.getpid() and word == _mine[1]:
        return []
    try:
        handle = os.open(_held(word), os.O_RDWR | getattr(os, "O_NOFOLLOW", 0))
    except OSError:
        return []
    try:
        if not seize(handle):
            return []
        os.lseek(handle, 0, os.SEEK_SET)
        return [Path(x) for x in os.read(handle, NOTED).decode("utf-8", "replace").split("\n") if x and os.path.isabs(x)]
    except OSError:
        return []
    finally:
        os.close(handle)


def left(path: Path, *, now: float | None = None) -> bool:
    """Whether nobody can still be at work on this file or folder. It has to have a name that KazProof gave."""
    found = _FOLDER.fullmatch(path.name) or _BESIDE.fullmatch(path.name) or _FILE.fullmatch(path.name)
    if found and found["maker"] and found["kind"] not in RUNS and (ended := _ended(found["maker"])) is not None:
        return ended
    try:
        changed = path.lstat().st_mtime
    except OSError:
        return False
    return (time.time() if now is None else now) - changed > (LONG if found and found["kind"] == "window" else OLD)


def _own(entry: os.DirEntry[str], *, folder: bool) -> bool:
    """A real file or folder of this account. A link leads to something that somebody else may still need."""
    about = entry.stat(follow_symlinks=False)
    linked = entry.is_symlink() or bool(getattr(about, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT)
    return not linked and entry.is_dir(follow_symlinks=False) == folder and (os.name == "nt" or about.st_uid == os.getuid())


def _clear(place: Path, *, former: bool = False, temporary: bool = False) -> int:
    removed = 0
    with suppress(OSError), os.scandir(place) as entries:
        for entry in entries:
            with suppress(OSError):  # Another program can remove it at the same moment, or still hold it.
                path = Path(entry.path)
                file, beside = _FILE.fullmatch(entry.name) or former and _FORMER.fullmatch(entry.name), _BESIDE.fullmatch(entry.name)
                if not (file or beside or temporary and _FOLDER.fullmatch(entry.name)) or not _own(entry, folder=not file) or not left(path):
                    continue
                if file:
                    path.unlink()
                elif not beside or all(_INSIDE.fullmatch(x.name) for x in path.iterdir()):
                    shutil.rmtree(path, ignore_errors=True)
                removed += not path.exists()
    return removed


def _first(place: Path) -> bool:
    """Whether this program did not look there yet."""
    known = os.path.normcase(os.path.abspath(place))
    with _guard:
        if known in _looked:
            return False
        _looked.add(known)
    return True


def clear(place: Path, *, once: bool = False, ours: bool = False) -> int:
    """Remove from a folder what a killed program left in it. Everything else in it stays, and what lies deeper is not looked at. In a folder that is `ours` alone, the names of earlier releases count as well."""
    return _clear(place, former=ours) if not once or _first(place) else 0


def clear_state(root: Path, *, once: bool = False) -> int:
    """The same for the folder of a state, with its content. Nobody but KazProof writes there."""
    if once and not _first(root / "blobs"):
        return 0
    removed = _clear(root, former=True)
    with suppress(OSError), os.scandir(root / "blobs") as entries:
        removed += sum(_clear(Path(x.path), former=True) for x in entries if len(x.name) == 2 and x.is_dir(follow_symlinks=False))
    return removed


def clear_temporary(*, once: bool = False) -> int:
    """The same for the temporary files of this account, and for the folders in which a killed program was at work. The files that said that their program is there go last and after a day, because something elsewhere can still name them."""
    place = Path(tempfile.gettempdir())
    if once and not _first(place):
        return 0
    removed = _clear(place, temporary=True)
    with suppress(OSError), os.scandir(place) as entries:
        for entry in entries:
            with suppress(OSError):
                if not (found := _HELD.fullmatch(entry.name)) or not _own(entry, folder=False):
                    continue
                removed += sum(map(_clear, _places(found["maker"])))
                if time.time() - entry.stat().st_mtime > OLD and _ended(found["maker"]):
                    os.unlink(entry.path)
    return removed
