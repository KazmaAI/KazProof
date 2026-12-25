"""Where a path leads, found without asking another computer.

On Windows, a link can lead to an address of the network, such as `\\\\server\\share`. Opening it contacts that computer and offers it the
name and a proof of the password of this account. A folder that somebody sent can hold such a link. So nothing in it is opened before every
link on the way was read, and reading a link does not follow it.
"""
from __future__ import annotations

import os
from pathlib import Path
import stat

from ..domain.errors import InvalidInput

MOST = 40  # links on one way
_JUNCTION, _LINK = 0xA0000003, 0xA000000C  # Other marks, such as those of a cloud folder, lead nowhere else.


class Elsewhere(InvalidInput):
    """The way leaves this computer."""


def linked(place: Path) -> bool:
    info = place.lstat()
    return stat.S_ISLNK(info.st_mode) or getattr(info, "st_reparse_tag", 0) in (_JUNCTION, _LINK)


def _foreign(path: Path) -> bool:
    return path.drive.startswith("\\")


def _plain(target: str) -> str:
    """Windows writes a target with a sign of its own in front: `\\\\?\\C:\\folder`, or `\\\\?\\UNC\\server\\share`."""
    return target[4:] if target.startswith("\\\\?\\") and target[5:6] == ":" else target


def settled(path: Path) -> Path:
    """The file or folder itself, behind all links. What does not exist stays as it is written. Refuses a way that leads to another computer, before anything there is asked."""
    path = Path(os.path.abspath(path)) if ".." not in path.parts else path.absolute()
    if _foreign(path):
        raise Elsewhere(f"{path.name or 'this'} lies on another computer")
    here, left, links = Path(path.anchor), list(path.parts[1:]), 0
    while left:
        name = left.pop(0)
        if name == "..":
            here = here.parent
            continue
        place = here / name
        try:
            link = linked(place)
            said = _plain(os.readlink(place)) if link else ""
            target = Path(said) if said and not said.startswith("\\\\?\\Volume{") else None  # A disk that stands in a folder of another one.
        except (FileNotFoundError, NotADirectoryError):
            return Path(os.path.normpath(place.joinpath(*left)))
        except OSError:  # Whoever opens it is told the reason.
            target = None
        if target is None:
            here = place
            continue
        links += 1
        if links > MOST:
            raise InvalidInput(f"{path.name} is a link that leads nowhere")
        if _foreign(target) or not target.is_absolute() and target.anchor.startswith("\\\\"):
            raise Elsewhere(f"{name} is a link to another computer, so it was not opened")
        if target.anchor:  # `\folder` begins at the drive of the link.
            here, left = Path(here.anchor if not target.drive else target.anchor), [*target.parts[1:], *left]
        else:
            left = [*target.parts, *left]
    return here


def there(path: Path) -> bool:
    """Whether this is a file that can be opened without leaving this computer."""
    try:
        return settled(path).is_file()
    except (InvalidInput, OSError):
        return False


def straight(folder: Path) -> None:
    """Refuse links in a folder that KazProof fills itself. It never makes one."""
    try:
        with os.scandir(folder) as found:
            wrong = next((x.name for x in found if linked(Path(x.path))), None)
    except (FileNotFoundError, NotADirectoryError):
        return
    if wrong is not None:
        raise InvalidInput(f"{wrong} in the state directory is a link. KazProof makes none, so it opens nothing there")
