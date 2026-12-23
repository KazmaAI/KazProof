"""The same capture with files that nobody could read."""
from __future__ import annotations

from collections.abc import Sequence
from dataclasses import replace

from kazproof.domain.records import Gap
from kazproof.evidence.points import Examined
from kazproof.evidence.site import Publication
from kazproof.evidence.translation import Translated
from kazproof.evidence.view import View
from kazproof.sources.manifest import Entry


def lock(view: View, places: Sequence[str]) -> View:
    """A place that ends in a slash is a folder that could not be listed. Others are single files."""
    folders = tuple(p for p in places if p.endswith("/"))
    kept = [Entry(path=e.path, status="unreadable", detail="denied") if e.path in places else e for e in view.manifest.entries if not e.path.startswith(folders or "/")]
    gaps = tuple(Gap(subject=p, reason="unreadable", detail="denied") for p in places)
    return View(view.source, "snapshot:locked", replace(view.manifest, entries=tuple(kept), gaps=(*view.manifest.gaps, *gaps)), view.content)


def asked(view: View, absent: Sequence[str]) -> View:
    """The capture of a published site, which only knows what it asked for."""
    return View(view.source, view.snapshot, replace(view.manifest, absent=tuple(absent)), view.content)


def site(before: Publication, docs: Sequence[str] = (), shown: Sequence[str] = ()) -> Publication:
    return Publication(before.site, lock(before.source, docs), lock(before.rendered, shown), before.languages, before._past)


def translation(before: Translated, docs: Sequence[str] = (), versions: Sequence[str] = ()) -> Translated:
    source = lock(before.source, docs)
    return Translated(before.spec, source, source if before.versions is before.source else lock(before.versions, versions), before.labels, before._pasts)


def recalled(before: Examined, now: Examined) -> list[str]:
    """What stays open although it is not seen now."""
    now.recall(before.points)
    return [p.told.removeprefix("Not checked again: ") for p in now.points if p.recalled]
