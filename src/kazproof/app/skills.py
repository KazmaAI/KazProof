"""Instructions for agents, as a folder that any of them can read. They are only written where the operator says."""
from __future__ import annotations

from collections.abc import Iterator
from importlib import resources
from importlib.resources.abc import Traversable
from pathlib import Path

from ..domain.errors import Conflict, InvalidInput
from ..storage.blobs import write_atomic
from .outcome import Outcome, count

NAME = "kazproof"


def _files(folder: Traversable, above: str = "") -> Iterator[tuple[str, bytes]]:
    for item in sorted(folder.iterdir(), key=lambda x: x.name):
        if item.is_dir():
            yield from _files(item, f"{above}{item.name}/")
        elif item.name.endswith(".md"):
            yield above + item.name, item.read_bytes().replace(b"\r\n", b"\n")


def files() -> dict[str, bytes]:
    return dict(_files(resources.files(__package__) / "skill"))


def write(output: Path) -> Outcome:
    """A file that somebody changed is never replaced."""
    folder = output.absolute() / NAME
    if output.is_file() or folder.is_file():
        raise InvalidInput(f"{output.name} is a file, name a folder")
    given = files()
    for name, data in given.items():
        if (path := folder / name).exists() and path.read_bytes().replace(b"\r\n", b"\n") != data:
            raise Conflict(f"{NAME}/{name} holds something else there. Move it away first, nothing was written")
    new = [name for name in given if not (folder / name).exists()]
    for name in new:
        write_atomic(folder / name, given[name])
    return Outcome("agent skill", {"folder": NAME, "files": sorted(given), "written": sorted(new)}, [f"{count(len(new), 'file')} written to {output.name}/{NAME}" if new else f"{output.name}/{NAME} holds these instructions already"], artifacts=[f"{NAME}/{x}" for x in sorted(given)])
