"""A folder of generated files that is replaced as one. Files that somebody else made or changed are never touched."""
from __future__ import annotations

from collections.abc import Mapping
import os
from pathlib import Path
import re
from typing import Any

from ..domain.errors import Conflict, InvalidInput
from ..domain.wire import canonical, digest_bytes, loads
from .blobs import sync_directory, write_atomic

LIST, NEXT = "manifest.json", "manifest.next.json"
_NAME = re.compile(r"[a-z0-9][a-z0-9._-]{0,100}")


def _listed(path: Path, form: str) -> dict[str, dict[str, Any]]:
    """Files of an earlier manifest with their digests. A file with this name that is no such manifest belongs to somebody else."""
    if path.is_symlink():
        raise Conflict(f"{path.name} in the output folder was not written by this command, choose another folder")
    try:
        data = loads(path.read_bytes().decode("utf-8"), path.name)
        if data.get("format") != form or not all(_NAME.fullmatch(n) and isinstance(x["sha256"], str) for n, x in data["files"].items()):
            raise InvalidInput(f"{path.name} is no list of generated files")
        return data["files"]
    except FileNotFoundError:
        return {}
    except (ValueError, KeyError, TypeError, AttributeError):
        raise Conflict(f"{path.name} in the output folder was not written by this command, choose another folder") from None


def _same(path: Path, digests: set[str]) -> bool:
    return digest_bytes(path.read_bytes()) in digests


def replace_all(folder: Path, form: str, files: Mapping[str, bytes], about: Mapping[str, Any]) -> dict[str, Any]:
    """Write the files and their manifest. If the process stops in between, a repetition finishes the work.

    The list of the new files is written first. Until the end both lists tell which files are ours.
    """
    if wrong := [n for n in files if not _NAME.fullmatch(n) or n in (LIST, NEXT)]:
        raise InvalidInput(f"{wrong[0]!r} is no name for a generated file")
    folder.mkdir(parents=True, exist_ok=True)
    known: dict[str, set[str]] = {}
    for name in (LIST, NEXT):
        for file, entry in _listed(folder / name, form).items():
            known.setdefault(file, set()).add(entry["sha256"])
    present = {p.name: p for p in folder.iterdir()}
    listed = {n: {"bytes": len(b), "sha256": digest_bytes(b)} for n, b in sorted(files.items())}
    for name in sorted({*files, *known} & present.keys()):
        path, ours = present[name], known.get(name, set()) | ({listed[name]["sha256"]} if name in listed else set())
        if path.is_symlink() or not path.is_file() or not _same(path, ours):
            raise Conflict(f"{name} in the output folder was changed or made by somebody else, move it away or choose another folder")
    manifest = {"format": form, "schema": 1, **about, "files": listed}
    data = (canonical(manifest) + "\n").encode("utf-8")
    write_atomic(folder / NEXT, data)
    for name, content in files.items():
        write_atomic(folder / name, content)
    for name in sorted(known.keys() - files.keys() & present.keys()):
        present[name].unlink(missing_ok=True)
    os.replace(folder / NEXT, folder / LIST)
    sync_directory(folder)
    return manifest


def read_all(folder: Path, form: str) -> tuple[dict[str, Any], dict[str, bytes]]:
    """What a complete folder says about itself, and its files. A file that is missing or was changed is no result."""
    if (folder / NEXT).exists():
        raise Conflict(f"{folder.name} was not written completely, repeat the command that writes it")
    listed = _listed(folder / LIST, form)
    if not listed:
        raise InvalidInput(f"{folder.name} holds no result of this kind")
    about, files = loads((folder / LIST).read_bytes().decode("utf-8"), LIST), {}
    for name, entry in listed.items():
        try:
            files[name] = (folder / name).read_bytes()
        except FileNotFoundError:
            raise Conflict(f"{name} is missing in {folder.name}") from None
        if digest_bytes(files[name]) != entry["sha256"]:
            raise Conflict(f"{name} in {folder.name} was changed after it was written")
    return about, files
