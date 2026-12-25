"""What the window remembers about this person: projects, name, language and look. It belongs to the account and to no project."""
from __future__ import annotations

from contextlib import contextmanager
import json
import os
from pathlib import Path
import threading
import time
from typing import Any, Iterator

from ...app.starting import name_of
from ...domain.errors import Conflict, InvalidInput, NotFound
from ...domain.people import person as is_person
from ...domain.wire import digest_bytes
from ...project import load_project
from ...storage.blobs import write_atomic
from . import computer

FILE, VERSION, MOST = "window.json", 1, 50
TURN, PATIENCE = "window.json.lock", 10.0  # Who holds this file may change the other one. The rest waits so many seconds.
PERMISSIONS = "permissions"  # the folder with a permission file for each project that has one
DEFAULTS = {"person": "", "language": "", "look": "system", "results": ""}  # `results` is the folder in which this person made the last check
folder = computer.settings  # The setup removes this folder if the person wants that, so both have to know the same place.


def _seize(handle: int) -> bool:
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


class Home:
    """More than one window can run for an account, so the file is read again whenever another program has written it."""

    def __init__(self, place: Path):
        self.place, self.lock = place, threading.RLock()
        self.problem, self.unread = "", False  # A file that could not be read is kept before a new one takes its name.
        self.known: dict[str, Any] = {"version": VERSION, "projects": [], **DEFAULTS}
        self.stamp = self._stamp()
        try:
            self.known = self._read()
        except FileNotFoundError:
            pass
        except (OSError, ValueError, RecursionError):  # This costs the list of projects and nothing else, so the window opens and says so.
            self.problem, self.unread = "the list of projects could not be read and begins anew", True

    def _read(self) -> dict[str, Any]:
        empty = {"version": VERSION, "projects": [], **DEFAULTS}
        found = json.loads(self._text())
        if not isinstance(found, dict) or found.get("version") != VERSION or not isinstance(found.get("projects"), list) or not all(isinstance(x, str) for x in found["projects"]):
            raise ValueError("another form")
        return {**empty, **{k: found[k] for k in ("projects", *DEFAULTS) if k in found and type(found[k]) is type(empty[k])}}

    def _stamp(self) -> tuple[int, ...] | None:
        try:
            about = (self.place / FILE).stat()
        except OSError:
            return None
        return about.st_mtime_ns, about.st_size, about.st_ino

    def _fresh(self, *, surely: bool = False) -> dict[str, Any]:
        """What the file says now. What this window knows stays if the file is gone, damaged or held, but nobody may write over a file that is only held."""
        with self.lock:
            stamp = self._stamp()
            if stamp is None:
                self.unread = False
            elif stamp != self.stamp:
                try:
                    self.known, self.unread = self._read(), False
                except (ValueError, RecursionError):
                    self.unread = True
                except OSError:
                    if surely:
                        raise
                    return self.known
                self.stamp = stamp
            return self.known

    data = property(_fresh)

    @contextmanager
    def _change(self) -> Iterator[dict[str, Any]]:
        """One change at a time, over all programs: read what is there, change it, write it."""
        with self.lock:
            self.place.mkdir(parents=True, exist_ok=True)
            handle, end = os.open(self.place / TURN, os.O_RDWR | os.O_CREAT, 0o600), time.monotonic() + PATIENCE
            try:
                while not _seize(handle):
                    if time.monotonic() > end:
                        raise Conflict("another KazProof is writing the list of projects. Try again in a moment")
                    time.sleep(0.02)
                data = dict(self._fresh(surely=True))
                yield data
                self._write(data)
            finally:
                os.close(handle)

    def _text(self) -> str:
        """Another program may hold the file for a moment. That is no damage, so it gets a second."""
        for _ in range(20):
            try:
                return (self.place / FILE).read_text(encoding="utf-8")
            except FileNotFoundError:
                raise
            except OSError:
                time.sleep(0.05)
        return (self.place / FILE).read_text(encoding="utf-8")

    def _write(self, data: dict[str, Any]) -> None:
        if self.unread:
            os.replace(self.place / FILE, self.place / f"{FILE}.unread")
            self.unread = False
        write_atomic(self.place / FILE, json.dumps(data, ensure_ascii=False, indent=1).encode("utf-8"))
        self.known, self.stamp = data, self._stamp()

    person = property(lambda self: self.data["person"])
    language = property(lambda self: self.data["language"])
    look = property(lambda self: self.data["look"])
    results = property(lambda self: self.data["results"])

    def set(self, **given: str) -> None:
        if given.get("person") and not (is_person(given["person"]) and given["person"].isprintable() and len(given["person"]) <= 200):
            raise InvalidInput("this name cannot stand in a history")
        with self._change() as data:
            data.update({k: v for k, v in given.items() if k in DEFAULTS})

    @staticmethod
    def ident(path: str) -> str:
        return digest_bytes(os.path.normcase(path).encode("utf-8", "surrogatepass"))[:16]

    def projects(self) -> list[dict[str, Any]]:
        return [self._told(x) for x in self.data["projects"]]

    def _told(self, path: str) -> dict[str, Any]:
        place = Path(path)
        told = {"id": self.ident(path), "path": path, "folder": place.parent.name, "name": place.parent.name, "problem": ""}
        try:
            told["name"] = name_of(load_project(place).project, told["folder"])
        except (OSError, ValueError) as error:
            told["problem"] = str(error) if place.is_file() else "the project file is not there any more"
        return told

    def remember(self, path: Path, results: Path | None = None) -> dict[str, Any]:
        """The newest stands first. Only a file that reads as a project gets into the list. `results` is the folder that this person chose for a new one."""
        text = str(self.settled(path) if path.exists() else path)
        load_project(Path(text))
        with self._change() as data:
            others = [x for x in data["projects"] if self.ident(x) != self.ident(text)]
            data["projects"] = [text, *others][:MOST]
            data["results"] = str(results or data["results"])
        return self._told(text)

    @staticmethod
    def settled(path: Path) -> Path:
        """One spelling for one place, whichever way leads to it. The letter of a network drive stays, because no project is opened under the address behind it."""
        real = path.resolve()
        return path.absolute() if real.drive.startswith("\\") else real

    def permissions_place(self, project: Path) -> Path:
        """Where the permission file of this project belongs, whether it exists or not. It lies here because nothing that comes with a project may allow anything."""
        return self.place / PERMISSIONS / f"{self.ident(str(self.settled(project)))}.toml"

    def permissions(self, project: Path) -> Path | None:
        """The permission file of this project, or None. Every command of the window that takes `--permissions` gets it by itself, see `cli.pressed`. To read it use this, and to change it write to `permissions_place`."""
        place = self.permissions_place(project)
        return place if place.is_file() else None

    def set_aside(self, project: Path) -> Path | None:
        """Make room for a new permission file. The present one keeps its content under another name and counts no more."""
        if (place := self.permissions(project)) is None:
            return None
        aside = next(p for n in range(1, 10_000) if not (p := place.with_name(f"{place.stem}.earlier-{n}.toml")).exists())
        return place.rename(aside)

    def forget(self, ident: str) -> None:
        self.path(ident)
        with self._change() as data:
            data["projects"] = [x for x in data["projects"] if self.ident(x) != ident]

    def path(self, ident: str) -> Path:
        found = next((x for x in self.data["projects"] if self.ident(x) == ident), None)
        if found is None:
            raise NotFound("this project is not in the list. Open it again")
        return Path(found)
