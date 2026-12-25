"""Which folders of this computer a cloud service copies to the internet, and where the results of a check are better kept.

Only names of folders, the settings of the services and those of Windows are read, and nothing in the folders themselves. A service that
nobody here knows is not found, so an empty answer means "none that is known" and never "nothing leaves this computer".
"""
from __future__ import annotations

from collections.abc import Iterator, Mapping, Sequence
from contextlib import suppress
import json
import os
from pathlib import Path
import re
import sys

from ...sources import local

NAME = "KazProof"  # the folder that is proposed for all checks together
NAMED = tuple((name, re.compile(pattern, re.IGNORECASE)) for name, pattern in (
    ("OneDrive", r"onedrive( ?- ?.+)?"), ("Dropbox", r"dropbox( \(.+\))?"), ("Google Drive", r"(google ?drive|my drive|googledrive-.+)( \(.+\))?"), ("iCloud", r"icloud ?(drive|photos)|mobile documents|com~apple~clouddocs")))
ROOTS = r"SOFTWARE\Microsoft\Windows\CurrentVersion\Explorer\SyncRootManager"  # every service that works with the Explorer registers its folders here
ONEDRIVE = r"Software\SyncEngines\Providers\OneDrive"
FIXED = 3  # what Windows calls a drive that stays in the computer


def _named(text: str) -> str:
    return next((name for name, pattern in NAMED if pattern.fullmatch(text)), "")


def _windows() -> Iterator[tuple[str, str]]:
    """The folders that the services told Windows about, with the name of the service."""
    import winreg

    def values(root: int, key: str) -> list[tuple[str, object]]:
        with suppress(OSError), winreg.OpenKey(root, key) as opened:
            return [winreg.EnumValue(opened, n)[:2] for n in range(winreg.QueryInfoKey(opened)[1])]
        return []

    def keys(root: int, key: str) -> list[str]:
        with suppress(OSError), winreg.OpenKey(root, key) as opened:
            return [winreg.EnumKey(opened, n) for n in range(winreg.QueryInfoKey(opened)[0])]
        return []
    for ident in keys(winreg.HKEY_LOCAL_MACHINE, ROOTS):  # "OneDrive!S-1-5-…!Personal|…"
        for _, path in values(winreg.HKEY_LOCAL_MACHINE, rf"{ROOTS}\{ident}\UserSyncRoots"):
            yield str(path), ident.partition("!")[0]
    for ident in keys(winreg.HKEY_CURRENT_USER, ONEDRIVE):
        for name, path in values(winreg.HKEY_CURRENT_USER, rf"{ONEDRIVE}\{ident}"):
            if name == "MountPoint":
                yield str(path), "OneDrive"


def known(home: Path, environ: Mapping[str, str] = os.environ, platform: str = sys.platform) -> dict[Path, str]:
    """The folders that a service copies, as far as it says so itself."""
    found = [(value, "OneDrive") for name, value in environ.items() if name.upper() in ("ONEDRIVE", "ONEDRIVECONSUMER", "ONEDRIVECOMMERCIAL")]
    for told in [*(Path(environ[x], "Dropbox/info.json") for x in ("APPDATA", "LOCALAPPDATA") if environ.get(x)), Path(home, ".dropbox/info.json")]:
        with suppress(OSError, ValueError, AttributeError, RecursionError):
            found += [(x["path"], "Dropbox") for x in json.loads(told.read_text(encoding="utf-8")).values() if isinstance(x, dict) and isinstance(x.get("path"), str)]
    if platform == "win32":
        found += _windows()
    if platform == "darwin" and (home / "Library/Mobile Documents/com~apple~CloudDocs/Documents").exists():  # The setting "Desktop & Documents Folders" is on.
        found += [(str(home / x), "iCloud") for x in ("Desktop", "Documents")]
    return {Path(path): _named(name) or name for path, name in found if path and Path(path).is_absolute()}


def _drive(path: Path) -> tuple[int, str]:
    """Kind and label of a drive of Windows. Only one that stays in the computer is asked for its label, because another one can answer late."""
    import ctypes
    root, label = path.anchor, ctypes.create_unicode_buffer(261)
    kind = ctypes.windll.kernel32.GetDriveTypeW(root)
    if kind == FIXED:
        ctypes.windll.kernel32.GetVolumeInformationW(root, label, 261, None, None, None, None, 0)
    return kind, label.value


def _same(path: Path, above: Path) -> bool:
    return Path(os.path.normcase(path)).is_relative_to(os.path.normcase(above))


def _ways(path: Path) -> list[Path]:
    """As it is written, and where it really lies. Another computer is asked for nothing, also if a link leads there."""
    with suppress(OSError, RuntimeError, ValueError):
        return [path, local.settled(path).resolve()]
    return [path]


def _there(folder: Path) -> bool:
    with suppress(OSError, RuntimeError, ValueError):
        return local.settled(folder).is_dir()
    return False


def service(path: Path, folders: Mapping[Path, str]) -> str:
    """The service that copies this folder, or an empty text. The folder need not exist yet."""
    for way in _ways(path):
        for above, name in folders.items():
            if any(_same(way, x) for x in _ways(above)):
                return name
        if name := next(filter(None, map(_named, way.parts)), ""):
            return name
        if sys.platform == "win32" and way.anchor and not way.drive.startswith("\\") and (name := _named(_drive(way)[1])):
            return name
    return ""


def _root(path: Path) -> Path | None:
    """The place at the top of the drive on which a folder lies, if somebody can keep results there."""
    if sys.platform == "win32":
        return Path(path.anchor) if path.anchor and not path.drive.startswith("\\") and _drive(path)[0] == FIXED else None
    try:
        device, top = path.stat().st_dev, path
        while top.parent != top and top.parent.stat().st_dev == device:
            top = top.parent
    except OSError:
        return None
    return top if os.access(top, os.W_OK) else None


def _together(one: Path, other: Path) -> bool:
    """Whether two folders lie on one drive."""
    if sys.platform == "win32":
        return os.path.normcase(one.drive) == os.path.normcase(other.drive)
    try:
        return one.stat().st_dev == other.stat().st_dev
    except OSError:
        return False


def proposed(home: Path, folders: Sequence[Path], last: Path | None, known: Mapping[Path, str]) -> Path | None:
    """Where the results can lie: where this person kept them last, or else on the drive of the documents. Never in a folder that a service copies, and never among the documents."""
    choices = [last] if last is not None and _there(last) else []
    for folder in folders:
        choices += [home / NAME] if _together(folder, home) else []
        choices += [root / NAME] if (root := _root(folder)) else []
    for choice in [*choices, home / NAME]:
        if not service(choice, known) and not any(_same(x, y) for folder in folders for x in _ways(choice) for y in _ways(folder)):
            return choice
    return None
