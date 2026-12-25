"""Read an explicitly selected directory. Never follows links and never writes to it."""
from __future__ import annotations

from collections.abc import Callable, MutableMapping
from dataclasses import replace
import os
from pathlib import Path
import stat

from ..domain.errors import Incomplete, InvalidInput
from ..domain.records import Gap
from ..domain.wire import digest_bytes
from ..project import Source
from . import select
from .manifest import Entry, Ignored, Manifest, Sink, content_entry, content_revision, entry_gaps

VERSION = "1"
MAX_ENTRIES = 500_000


class Unstable(Exception):
    """The file changed while it was read, so the bytes may never have existed together."""


class TooLarge(Exception):
    pass


def is_link(info: os.stat_result) -> bool:
    return stat.S_ISLNK(info.st_mode) or bool(getattr(info, "st_file_attributes", 0) & 0x400)


def _read(path: Path, limit: int) -> bytes:
    flags = os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0)
    handle = os.open(path, flags)
    with os.fdopen(handle, "rb") as stream:
        before = os.fstat(stream.fileno())
        if before.st_size > limit:
            raise TooLarge
        # One extra byte reveals growth. A larger request would reserve the whole limit for every file.
        data = stream.read(before.st_size + 1)
        after = os.fstat(stream.fileno())
    if (before.st_size, before.st_mtime_ns) != (after.st_size, after.st_mtime_ns) or len(data) != after.st_size:
        raise Unstable
    return data


def plain_file(path: Path, limit: int) -> bytes:
    """The content of one file, or in words why it cannot be read."""
    try:
        if is_link(path.lstat()):
            raise InvalidInput("it is a link")
        return _read(path, limit)
    except TooLarge:
        raise InvalidInput(f"it is larger than {limit >> 20} MiB") from None
    except Unstable:
        raise InvalidInput("it changed while it was read") from None
    except OSError as error:
        raise InvalidInput(error.strerror or type(error).__name__) from None


def language_of(source: Source, path: str, default: str) -> str:
    """A pattern that names exactly this file says more than one that fits many."""
    if (exact := next((x for x, patterns in source.locales.items() if path in patterns), None)) is not None:
        return exact
    for language, patterns in source.locales.items():
        if select.first(patterns, path):
            return language
    return source.language or default


def policy_of(source: Source) -> dict[str, object]:
    return {"include": source.include, "exclude": source.exclude, "max_file_bytes": source.max_file_bytes}


def _walk(root: Path, source: Source, ignored: list[Ignored], gaps: list[Gap]):
    """Yield files in a stable order without entering links or ignored directories."""
    pending = [""]
    while pending:
        folder = pending.pop()
        try:
            with os.scandir(root / folder if folder else root) as listing:
                found = sorted(listing, key=lambda e: e.name)
        except OSError as error:
            if not folder:
                raise
            gaps.append(Gap(subject=folder + "/", reason="unreadable", detail=error.strerror or ""))
            continue
        for item in found:
            path = f"{folder}/{item.name}" if folder else item.name
            info = item.stat(follow_symlinks=False)
            if is_link(info):
                rule = select.ignored(path, source.exclude) or select.ignored_directory(path, source.exclude)
                if rule:
                    ignored.append(Ignored(path=path, rule=rule))
                else:
                    yield path, "link"
            elif stat.S_ISDIR(info.st_mode):
                rule = select.ignored_directory(path, source.exclude)
                if rule:
                    ignored.append(Ignored(path=path, rule=rule))
                else:
                    pending.append(path)
            elif rule := select.ignored(path, source.exclude):
                ignored.append(Ignored(path=path, rule=rule))
            elif not select.first(source.include, path):
                ignored.append(Ignored(path=path, rule="not included"))
            else:
                yield path, "file" if stat.S_ISREG(info.st_mode) else "special"


def _entry(source: Source, path: str, default_language: str, sink: Sink) -> Entry:
    try:
        for attempt in (1, 2):
            try:
                data = _read(source.root / path, source.max_file_bytes)
                break
            except Unstable:
                if attempt == 2:
                    raise
        return content_entry(path, data, language_of(source, path, default_language), sink)
    except Unstable:
        return Entry(path=path, status="changed_while_reading", detail="changed during two reads")
    except TooLarge:
        return Entry(path=path, status="too_large", detail=f"limit {source.max_file_bytes} bytes")
    except OSError as error:
        return Entry(path=path, status="unreadable", detail=error.strerror or "")


def capture(source: Source, default_language: str, sink: Sink, *, read: Callable[[str], Entry] | None = None) -> Manifest:
    """`read` replaces how one file is read."""
    try:
        info = source.root.lstat()
    except OSError:
        raise Incomplete(f"source {source.id} directory is missing or unreadable") from None
    if is_link(info) or not stat.S_ISDIR(info.st_mode):
        raise Incomplete(f"source {source.id} is not a plain directory")
    entries: list[Entry] = []
    ignored: list[Ignored] = []
    gaps: list[Gap] = []
    for path, form in _walk(source.root, source, ignored, gaps):
        if len(entries) >= MAX_ENTRIES:
            gaps.append(Gap(subject="*", reason="too_many_files", detail=f"stopped after {MAX_ENTRIES}"))
            break
        if form != "file":
            entries.append(Entry(path=path, status="link" if form == "link" else "unreadable", detail="not a regular file"))
            continue
        entries.append(read(path) if read else _entry(source, path, default_language, sink))
    entries.sort(key=lambda e: e.path)
    ignored.sort(key=lambda e: e.path)
    gaps = sorted([*gaps, *entry_gaps(entries)], key=lambda g: (g.subject, g.reason))
    return Manifest(source=source.id, adapter="files", adapter_version=VERSION, revision=content_revision(entries),
                    policy=policy_of(source), entries=tuple(entries), ignored=tuple(ignored), gaps=tuple(gaps))


def look(source: Source, default_language: str, seen: MutableMapping[tuple[str, int, int], Entry]) -> Manifest:
    """What a capture would hold now. Nothing is stored. A file with the size and the time of a file that was `seen` before is not read again."""
    def read(path: str) -> Entry:
        try:
            info = (source.root / path).lstat()
        except OSError as error:
            return Entry(path=path, status="unreadable", detail=error.strerror or "")
        key = str(source.root / path), info.st_size, info.st_mtime_ns
        if key not in seen or info.st_size > source.max_file_bytes:  # The limit can be another one than before.
            found = _entry(source, path, default_language, digest_bytes)
            if found.blob is None:
                return found
            seen[key] = found
        return replace(seen[key], path=path, language=language_of(source, path, default_language))
    return capture(source, default_language, digest_bytes, read=read)
