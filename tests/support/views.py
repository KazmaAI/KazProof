"""Snapshots of in-memory files for tests of evidence and comparison."""
from __future__ import annotations

import hashlib

from kazproof.domain.records import Gap, Locator, Selector
from kazproof.evidence.resolve import Prior, Resolution, resolve
from kazproof.evidence.view import View
from kazproof.sources.manifest import Manifest, content_entry


def view(files: dict[str, str | bytes], *, source: str = "source:s", gaps: tuple[tuple[str, str], ...] = (), snapshot: str | None = None) -> View:
    blobs: dict[str, bytes] = {}

    def sink(data: bytes) -> str:
        name = hashlib.sha256(data).hexdigest()
        blobs[name] = data
        return name
    entries = [content_entry(p, d.encode() if isinstance(d, str) else d, "ar" if ".ar." in p else "en", sink) for p, d in sorted(files.items())]
    manifest = Manifest(source=source, adapter="files", adapter_version="1", revision="test", policy={}, entries=tuple(entries),
                        gaps=tuple(Gap(subject=s, reason=r) for s, r in gaps))
    return View(source, snapshot or "snapshot:" + hashlib.sha256(manifest.encode()).hexdigest()[:12], manifest, blobs.__getitem__)


def selector(form: str, path: str = "a.md", key: str | None = None, **extra) -> Selector:
    return Selector(id="selector:x", rev=1, project="p", source="source:s", form=form, path=path, key=key, **extra)


def follow(sel: Selector, before: View, after: View) -> tuple[Resolution, Resolution]:
    """Resolve in the first snapshot, then carry that result into the second."""
    first = resolve(sel, before)
    assert first.locator is not None, first
    return first, resolve(sel, after, Prior(before, first.locator, first.content))


__all__ = ["Locator", "follow", "resolve", "selector", "view"]
