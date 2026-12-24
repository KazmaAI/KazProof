"""What the window remembers about this person: projects, name, language and look. It belongs to the account and to no project."""
from __future__ import annotations

from collections.abc import Mapping
import json
import os
from pathlib import Path
import sys
import threading
from typing import Any

from ...domain.errors import InvalidInput, NotFound
from ...domain.people import person as is_person
from ...domain.wire import digest_bytes
from ...project import load_project
from ...storage.blobs import write_atomic

FILE, VERSION, MOST = "window.json", 1, 50
DEFAULTS = {"person": "", "language": "", "look": "system"}


def folder(environ: Mapping[str, str] = os.environ, platform: str = sys.platform) -> Path:
    """The usual place of the system for settings, or the one that KAZPROOF_HOME names."""
    if named := environ.get("KAZPROOF_HOME"):
        return Path(named)
    if platform == "win32":
        return Path(environ.get("LOCALAPPDATA") or Path.home() / "AppData/Local") / "KazProof"
    if platform == "darwin":
        return Path.home() / "Library/Application Support/KazProof"
    return Path(environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "kazproof"


class Home:
    def __init__(self, place: Path):
        self.place, self.lock = place, threading.RLock()
        self.problem, self.unread = "", False  # A file that could not be read is kept before a new one takes its name.
        self.data = self._read()

    def _read(self) -> dict[str, Any]:
        """A damaged file costs the list of projects and nothing else, so the window opens and says so."""
        empty = {"version": VERSION, "projects": [], **DEFAULTS}
        try:
            found = json.loads((self.place / FILE).read_text(encoding="utf-8"))
            if not isinstance(found, dict) or found.get("version") != VERSION or not isinstance(found.get("projects"), list) or not all(isinstance(x, str) for x in found["projects"]):
                raise ValueError("another form")
            return {**empty, **{k: found[k] for k in ("projects", *DEFAULTS) if k in found and type(found[k]) is type(empty[k])}}
        except FileNotFoundError:
            return empty
        except (OSError, ValueError, RecursionError):
            self.problem, self.unread = "the list of projects could not be read and begins anew", True
            return empty

    def _write(self) -> None:
        self.place.mkdir(parents=True, exist_ok=True)
        if self.unread:
            os.replace(self.place / FILE, self.place / f"{FILE}.unread")
            self.unread = False
        write_atomic(self.place / FILE, json.dumps(self.data, ensure_ascii=False, indent=1).encode("utf-8"))

    person = property(lambda self: self.data["person"])
    language = property(lambda self: self.data["language"])
    look = property(lambda self: self.data["look"])

    def set(self, **given: str) -> None:
        if given.get("person") and not (is_person(given["person"]) and given["person"].isprintable() and len(given["person"]) <= 200):
            raise InvalidInput("this name cannot stand in a history")
        with self.lock:
            self.data.update({k: v for k, v in given.items() if k in DEFAULTS})
            self._write()

    @staticmethod
    def ident(path: str) -> str:
        return digest_bytes(os.path.normcase(path).encode("utf-8", "surrogatepass"))[:16]

    def projects(self) -> list[dict[str, Any]]:
        return [self._told(x) for x in self.data["projects"]]

    def _told(self, path: str) -> dict[str, Any]:
        place = Path(path)
        told = {"id": self.ident(path), "path": path, "folder": place.parent.name, "name": place.parent.name, "problem": ""}
        try:
            told["name"] = load_project(place).project
        except (OSError, ValueError) as error:
            told["problem"] = str(error) if place.is_file() else "the project file is not there any more"
        return told

    def remember(self, path: Path) -> dict[str, Any]:
        """The newest stands first. Only a file that reads as a project gets into the list."""
        text = str(path.resolve() if path.exists() else path)
        load_project(Path(text))
        with self.lock:
            others = [x for x in self.data["projects"] if self.ident(x) != self.ident(text)]
            self.data["projects"] = [text, *others][:MOST]
            self._write()
        return self._told(text)

    def forget(self, ident: str) -> None:
        self.path(ident)
        with self.lock:
            self.data["projects"] = [x for x in self.data["projects"] if self.ident(x) != ident]
            self._write()

    def path(self, ident: str) -> Path:
        found = next((x for x in self.data["projects"] if self.ident(x) == ident), None)
        if found is None:
            raise NotFound("this project is not in the list. Open it again")
        return Path(found)
