"""Files without lines are read into text when they are captured. Every place in that text then stays what it was, also after an update."""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace

from ..extract import documents
from .manifest import Manifest, Sink

POLICY = "readers"  # which versions read the files of a capture


def attach(manifest: Manifest, content: Callable[[str], bytes], sink: Sink, last: Manifest | None) -> Manifest:
    """Read each file that is new or that another version read before. `last` is the capture before this one."""
    known = {}
    if last is not None:
        versions = last.policy.get(POLICY) or {}
        same = {media for media, (name, version, _) in documents.TRANSCRIBERS.items() if versions.get(name) == version}
        known = {(e.blob, e.media_type): e.transcript for e in last.entries if e.transcript is not None and e.media_type in same}
    entries, used = [], {}
    for entry in manifest.entries:
        if entry.blob is not None and entry.media_type in documents.TRANSCRIBERS:
            name, version, _ = documents.TRANSCRIBERS[entry.media_type]
            used[name] = version
            key = entry.blob, entry.media_type
            if key not in known:
                known[key] = sink(documents.transcribe(content(entry.blob), entry.media_type).encode())
            entry = replace(entry, transcript=known[key])
        entries.append(entry)
    return replace(manifest, entries=tuple(entries), policy={**manifest.policy, POLICY: dict(sorted(used.items()))}) if used else manifest
