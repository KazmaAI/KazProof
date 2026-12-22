"""Read committed trees through Git object commands. The working copy, hooks and filters are never used."""
from __future__ import annotations

from collections.abc import Iterator
import os
from pathlib import Path
import re
import shutil
import subprocess

from ..domain.errors import Incomplete, InvalidInput
from ..domain.records import Gap
from ..project import Source
from . import select
from .files import language_of, policy_of
from .manifest import Entry, Ignored, Manifest, Sink, content_entry, entry_gaps

VERSION = "1"
TIMEOUT = 120
_SAFE = ("-c", "core.fsmonitor=false", "-c", f"core.hooksPath={os.devnull}", "-c", "protocol.allow=never",
         "-c", "core.pager=cat", "-c", "credential.helper=", "--no-optional-locks", "--no-replace-objects")


class MissingRevision(Incomplete):
    """The requested commit is absent, for example in a shallow or unfetched clone."""


def _environment() -> dict[str, str]:
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith("GIT_")}
    env.update(GIT_TERMINAL_PROMPT="0", GIT_CONFIG_NOSYSTEM="1", GIT_OPTIONAL_LOCKS="0", GIT_NO_LAZY_FETCH="1",
               LC_ALL="C", GIT_PAGER="cat")
    return env


def _command(root: Path, *args: str) -> list[str]:
    program = shutil.which("git")
    if program is None:
        raise Incomplete("the git program is not installed, use a files source instead")
    return [program, *_SAFE, "-C", str(root), *args]


def run(root: Path, *args: str) -> bytes:
    try:
        done = subprocess.run(_command(root, *args), env=_environment(), stdin=subprocess.DEVNULL, capture_output=True,
                              timeout=TIMEOUT, check=False)
    except subprocess.TimeoutExpired:
        raise Incomplete(f"git {args[0]} did not finish in {TIMEOUT} seconds") from None
    if done.returncode:
        message = done.stderr.decode("utf-8", "replace").strip().splitlines()
        raise Incomplete(f"git {args[0]} failed: {message[-1] if message else 'no message'}")
    return done.stdout


def resolve(root: Path, revision: str) -> str:
    """Return the full commit ID for a branch, tag or commit."""
    if revision.startswith("-"):
        raise InvalidInput("a revision cannot start with a dash")
    run(root, "rev-parse", "--git-dir")
    try:
        found = run(root, "rev-parse", "--verify", "--quiet", "--end-of-options", revision + "^{commit}")
    except Incomplete:
        raise MissingRevision(f"revision {revision} does not exist in this repository, fetch it first") from None
    return found.decode("ascii").strip()


def tree(root: Path, commit: str) -> Iterator[tuple[str, str, str, int | None, bytes]]:
    """Yield mode, type, object, size and raw path below the source directory."""
    for row in run(root, "ls-tree", "-r", "-z", "-l", commit).split(b"\0"):
        if row:
            meta, _, path = row.partition(b"\t")
            mode, form, name, size = meta.decode("ascii").split()
            yield mode, form, name, None if size == "-" else int(size), path


def read_objects(root: Path, names: list[str]) -> Iterator[bytes]:
    """Stream blobs in the requested order through one process."""
    if not names:
        return
    with subprocess.Popen(_command(root, "cat-file", "--batch"), env=_environment(), stdin=subprocess.PIPE,
                          stdout=subprocess.PIPE, stderr=subprocess.DEVNULL) as process:
        assert process.stdin and process.stdout
        try:
            for name in names:
                process.stdin.write(name.encode("ascii") + b"\n")
                process.stdin.flush()
                header = process.stdout.readline().split()
                if len(header) != 3 or header[1] != b"blob":
                    raise Incomplete(f"git object {name} is missing, the clone is incomplete")
                size = int(header[2])
                data = process.stdout.read(size)
                if len(data) != size or process.stdout.read(1) != b"\n":
                    raise Incomplete(f"git object {name} ended early")
                yield data
        finally:
            process.stdin.close()
            process.stdout.close()
            process.terminate()


def _name(raw: bytes) -> str | None:
    """Decode a tree path. Return None if it cannot be stored as a portable relative path."""
    try:
        path = raw.decode("utf-8")
    except UnicodeDecodeError:
        return None
    parts = path.split("/")
    if "\\" in path or re.match(r"[A-Za-z]:", path) or any(p in ("", ".", "..") for p in parts):
        return None
    return path


def capture(source: Source, default_language: str, sink: Sink) -> Manifest:
    if not source.root.is_dir():
        raise Incomplete(f"source {source.id} directory is missing or unreadable")
    commit = resolve(source.root, source.revision or "HEAD")
    entries: list[Entry] = []
    ignored: list[Ignored] = []
    gaps: list[Gap] = []
    wanted: list[tuple[str, str]] = []
    for mode, form, name, size, raw in tree(source.root, commit):
        path = _name(raw)
        if path is None:
            gaps.append(Gap(subject=raw.decode("utf-8", "backslashreplace"), reason="unsafe_path"))
        elif rule := select.ignored(path, source.exclude):
            ignored.append(Ignored(path=path, rule=rule))
        elif not select.first(source.include, path):
            ignored.append(Ignored(path=path, rule="not included"))
        elif form == "commit":
            entries.append(Entry(path=path, status="submodule", detail=f"commit {name}"))
        elif mode == "120000":
            entries.append(Entry(path=path, status="link", detail="not followed"))
        elif size is not None and size > source.max_file_bytes:
            entries.append(Entry(path=path, status="too_large", size=size, detail=f"limit {source.max_file_bytes} bytes"))
        else:
            wanted.append((path, name))
    for (path, _), data in zip(wanted, read_objects(source.root, [name for _, name in wanted]), strict=True):
        entries.append(content_entry(path, data, language_of(source, path, default_language), sink))
    entries.sort(key=lambda e: e.path)
    ignored.sort(key=lambda e: e.path)
    gaps = sorted([*gaps, *entry_gaps(entries)], key=lambda g: (g.subject, g.reason))
    return Manifest(source=source.id, adapter="git", adapter_version=VERSION, revision=commit, policy=policy_of(source),
                    entries=tuple(entries), ignored=tuple(ignored), gaps=tuple(gaps))
