"""Instructions for agents, as a folder that any of them can read. They are only written if somebody asks for it, to a named folder or to the two in which agents look for skills."""
from __future__ import annotations

from collections.abc import Iterator, Mapping
from importlib import resources
from importlib.resources.abc import Traversable
import json
from pathlib import Path

from ..domain.errors import Conflict, InvalidInput
from ..domain.wire import digest_bytes
from ..storage.blobs import write_atomic
from .outcome import Outcome, count

NAME = "kazproof"
PLACES = {"claude": ".claude/skills", "agents": ".agents/skills"}  # below the home folder: Claude reads the first one, and the second one is the common place of the other agents
HERE = "references/this-computer.md"  # how to begin a command, for an agent that does not know the word kazproof
RECORD = "written.json"  # what KazProof wrote, so that an update replaces its own files and nothing that somebody changed


def home() -> Path:
    return Path.home()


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


def _here(program: str) -> bytes:
    """Only an installed KazProof has a beginning that works from everywhere."""
    return f"""# KazProof on this computer

If the command `kazproof` is not known, begin each command with this in its place:

```
{program}
```
""".encode()


def _bare(data: bytes) -> bytes:
    return data.replace(b"\r\n", b"\n")


def _written(folder: Path) -> dict[str, str]:
    try:
        found = json.loads((folder / RECORD).read_text(encoding="utf-8"))["files"]
        return {k: v for k, v in found.items() if isinstance(v, str)}
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return {}


def _state(folder: Path, given: Mapping[str, bytes]) -> str:
    """`none`, `ready`, `old` if an update has other instructions, or `changed` if somebody wrote into them."""
    there = {name: _bare(path.read_bytes()) for name in {*given, *_written(folder)} if (path := folder / name).is_file()}
    if not there:
        return "changed" if folder.exists() and (folder.is_file() or any(folder.iterdir())) else "none"
    known = _written(folder)
    if any(data != given.get(name) and digest_bytes(data) != known.get(name) for name, data in there.items()):
        return "changed"
    return "ready" if there == dict(given) else "old"


def _told(program: str | None) -> tuple[dict[str, bytes], list[dict[str, str]]]:
    given = {**files(), **({HERE: _here(program)} if program else {})}
    return given, [{"for": name, "folder": str(folder := home() / place / NAME), "state": _state(folder, given)} for name, place in PLACES.items()]


def state(program: str | None) -> Outcome:
    """Whether the agents of this account know KazProof. Looking writes nothing."""
    _, places = _told(program)
    return Outcome("agent skill", {"places": places, "ready": all(x["state"] == "ready" for x in places)}, [f"{x['folder']}: {x['state']}" for x in places])


def install(program: str | None) -> Outcome:
    """Every agent of this account that reads one of the two folders knows KazProof then. Nothing is started, and no setting of an agent is touched."""
    given, places = _told(program)
    if changed := [x["folder"] for x in places if x["state"] == "changed"]:
        raise Conflict(f"somebody changed the files in {' and '.join(changed)}. Move them away first, nothing was written")
    todo = [x for x in places if x["state"] != "ready"]
    for one in todo:
        folder = Path(one["folder"])
        for name in _written(folder).keys() - given.keys():
            (folder / name).unlink(missing_ok=True)
        write_atomic(folder / RECORD, json.dumps({"version": 1, "files": {**_written(folder), **{k: digest_bytes(v) for k, v in given.items()}}}, indent=1).encode())
        for name, data in given.items():
            write_atomic(folder / name, data)
    lines = [*(f"Written to {x['folder']}" for x in todo)] or ["Your agents know KazProof already"]
    return Outcome("agent skill", {"places": [{**x, "state": "ready"} for x in places], "written": [x["folder"] for x in todo], "ready": True},
                   [*lines, "", "Open Claude or another agent that works on this computer, and write for example:", "  Use KazProof to check my documents"])


def remove(program: str | None) -> Outcome:
    """Take out what KazProof wrote. A file that somebody changed stays."""
    _, places = _told(program)
    gone, kept = [], []
    for one in places:
        folder, known = Path(one["folder"]), _written(Path(one["folder"]))
        for name, digest in known.items():
            if (path := folder / name).is_file():
                if digest_bytes(_bare(path.read_bytes())) == digest:
                    path.unlink()
                else:
                    kept.append(str(path))
        if known:
            gone.append(one["folder"])
            (folder / RECORD).unlink(missing_ok=True)
        for empty in (folder / "references", folder):
            if empty.is_dir() and not any(empty.iterdir()):
                empty.rmdir()
    return Outcome("agent skill", {"removed": gone, "kept": kept}, [*(f"Removed from {x}" for x in gone), *(f"Kept, because somebody changed it: {x}" for x in kept)] or ["KazProof wrote no instructions for agents here"])
