"""Files without lines are read into text when they are captured. Every place in that text then stays what it was, also after an update."""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, replace
from typing import Protocol

from ..domain.records import Gap
from ..extract import documents
from ..extract.layout import Sheet
from ..extract.transcript import Problem, Transcript
from .manifest import Entry, Manifest, Sink

POLICY = "readers"  # how the files of a capture became text
UNRECOGNIZED = "unrecognized"


class Recognizer(Protocol):
    """A program that recognizes characters in pictures, within what the operator allows."""

    name: str  # Files are read again if it differs.

    def room(self, pictures: int) -> str:
        """Why a file with so many pictures is not read now, or nothing."""

    def __call__(self, picture: bytes) -> list[Sheet]: ...


@dataclass(frozen=True)
class _Known:
    text: str  # the stored transcript
    version: str  # of the reader
    pictures: int = 0  # without recognized text
    name: str = ""  # who recognized the others


def _known(last: Manifest) -> dict[tuple[str, str], _Known]:
    """What the last capture read, by content and reader."""
    policy = last.policy.get(POLICY) or {}
    versions, former, pictures, names = (policy.get(k) or {} for k in ("versions", "former", "pictures", "recognized"))
    found = {}
    for entry in last.entries:
        reader = documents.transcriber(entry.media_type, scan=True) if entry.transcript is not None else None
        if reader is not None:
            found[entry.blob, reader.name] = _Known(entry.transcript, former.get(entry.path) or versions.get(reader.name, ""), pictures.get(entry.path, 0), names.get(entry.path, ""))
    return found


def attach(manifest: Manifest, content: Callable[[str], bytes], sink: Sink, last: Manifest | None, scan: Callable[[str], bool] = lambda path: False, recognizer: Recognizer | None = None) -> Manifest:
    """Read each file that is new or that another version read before. `last` is the capture before this one, and `scan` tells which pictures are pages.

    Recognized text stays when nobody may recognize it any more, also if a new version of the reader would look at the file in another way. It is still what the picture shows.
    """
    known, done = _known(last) if last is not None else {}, set()
    entries, used, former, waiting, names = [], {}, {}, {}, {}
    for entry in manifest.entries:
        by = documents.transcriber(entry.media_type, scan(entry.path)) if entry.blob is not None else None
        if by is not None:
            key = entry.blob, by.name
            have = known.get(key)
            if key not in done and (have is None or _again(have, by, recognizer)):
                found = _read(content(entry.blob), by, recognizer)
                if have is None or not have.name or found.pictures <= have.pictures:
                    have = _Known(sink(found.encode()), by.version, found.pictures, found.recognizer)
            done.add(key)
            known[key] = have
            used[by.name] = by.version
            for table, value in ((former, have.version if have.version != by.version else ""), (waiting, have.pictures), (names, have.name)):
                if value:
                    table[entry.path] = value
            entry = replace(entry, transcript=have.text)
        entries.append(entry)
    if not used:
        return manifest
    policy = {k: v for k, v in (("versions", dict(sorted(used.items()))), ("former", former), ("pictures", waiting), ("recognized", names)) if v}
    gaps = [*(g for g in manifest.gaps if g.reason != UNRECOGNIZED), *(_gap(e, waiting[e.path]) for e in entries if e.path in waiting)]
    return replace(manifest, entries=tuple(entries), policy={**manifest.policy, POLICY: policy}, gaps=tuple(gaps))


def _again(have: _Known, by: documents.Transcriber, recognizer: Recognizer | None) -> bool:
    if recognizer is None:
        return have.version != by.version and not have.name
    return have.version != by.version or have.pictures > 0 or have.name not in ("", recognizer.name)


def _gap(entry: Entry, pictures: int) -> Gap:
    return Gap(subject=entry.path, reason=UNRECOGNIZED, detail=f"{pictures} picture{'s' if pictures > 1 else ''} of text in it {'were' if pictures > 1 else 'was'} not recognized")


def _read(data: bytes, by: documents.Transcriber, recognizer: Recognizer | None) -> Transcript:
    """First without the program, because only that tells how much it would have to do."""
    found = documents.transcribe(data, by)
    if recognizer is None or not found.pictures:
        return found
    if why := recognizer.room(found.pictures):
        return replace(found, problems=(*found.problems, Problem("unsupported", why)))
    return documents.transcribe(data, by, recognizer, recognizer.name)
