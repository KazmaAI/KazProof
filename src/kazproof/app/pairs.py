"""Which pages of a project are versions of each other in another language: what the project file says, what the names of the files tell, and how many pages that covers. No file is opened for it."""
from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from itertools import islice
import re
import time
from typing import Any

from ..domain.errors import KazProofError
from ..domain.records import named_id
from ..evidence.view import View
from ..extract.documents import DOCUMENTS, TRANSCRIBERS
from ..project import Project, Source
from ..sources import files, naming, select
from ..sources.manifest import media_type
from ..sources.routes import LANG, PAGE, fields, fill
from ..sources.translations import origins, places
from ..storage.store import Store
from . import workspace
from .capture import current_view
from .outcome import count

ROLES = ("publication", "translation")  # What governs is compared by its rules and never as a version.
MOST, SECONDS = 200_000, 10.0  # names of one folder that are looked at
SHOWN = 5


@dataclass
class Names:
    """The pages of each source by their paths. `more` holds sources of which not every name was read, `unknown` those of which nobody knows any."""

    pages: dict[str, tuple[str, ...]] = field(default_factory=dict)
    more: list[str] = field(default_factory=list)
    unknown: list[str] = field(default_factory=list)


def usual(tag: str) -> tuple[str, str]:
    """The signs of a language that every new project knows."""
    return f"**/{tag}/**", f"**/*.{tag}.*"


def is_page(path: str) -> bool:
    kind = media_type(path)
    return kind in DOCUMENTS or kind in TRANSCRIBERS


def names_in(source: Source, seconds: float = SECONDS) -> tuple[tuple[str, ...], bool]:
    """The pages below the folder of a source, and whether that is all. Nothing is read but the names."""
    until, found = time.monotonic() + seconds, []
    for number, (path, form) in enumerate(islice(files._walk(source.root, source, [], []), MOST + 1)):
        if number == MOST or time.monotonic() > until:
            return tuple(found), False
        if form == "file" and is_page(path):
            found.append(path)
    return tuple(sorted(found)), True


def names_of(project: Project, clock: Any, store: Store | None = None) -> Names:
    """As the folders are now. What cannot be looked into now, such as a site, counts as it was captured last."""
    found = Names()
    for source in project.sources:
        if source.role not in (*ROLES, "obligation"):
            continue
        if source.kind in ("files", "html"):
            try:
                place = workspace.located(project, source, clock())
                found.pages[source.id], whole = names_in(place)
                found.more += [] if whole else [source.id]
                continue
            except (KazProofError, OSError):
                pass
        view = current_view(store, named_id("source", source.id)) if store else None
        if view is None:
            found.unknown.append(source.id)
        else:
            found.pages[source.id] = tuple(p for p in sorted(view.entries) if view.is_document(p))
    return found


# What the project file covers ------------------------------------------------------------------------------

def covered(project: Project, names: Names) -> list[dict[str, Any]]:
    """For each pair of folders and each language: originals, those with a version, those without, and versions without an original."""
    rows = []
    for spec in project.translations:
        if not spec.pages or spec.source not in names.pages or spec.versions not in names.pages:
            continue
        here, there = names.pages[spec.source], frozenset(names.pages[spec.versions])
        originals, wanted = frozenset(here), {}
        source = next(s for s in project.sources if s.id == spec.source)
        for place in places(spec, spec.pages, here, there, lambda p, source=source: files.language_of(source, p, project.languages[0])):
            wanted.setdefault(place.path, place)
        for tag in spec.languages:
            mine = [x for x in wanted.values() if x.language == tag]
            paired, lacking = [x for x in mine if x.path in there], [x for x in mine if x.path not in there]
            strays = [p for p in sorted(there) if p not in wanted and (found := [x for x in origins(spec, spec.pages, p) if x.language == tag]) and not any(x.original in originals for x in found)]
            rows.append({"id": spec.id, "source": spec.source, "versions": spec.versions, "original": spec.original, "language": tag, "originals": len(mine), "paired": len(paired), "without": len(lacking), "strays": len(strays),
                         "examples": [{"original": x.original, "version": x.path} for x in paired[:3]], "lacking": [x.original for x in lacking[:SHOWN]], "extra": strays[:SHOWN],
                         "_paired": [(spec.source, x.original) for x in paired], "_versions": [(spec.versions, x.path) for x in paired]})
    return rows


def spoken(project: Project, names: Names) -> dict[str, list[tuple[str, str]]]:
    """The pages by the language in which they are read."""
    found: dict[str, list[tuple[str, str]]] = {x: [] for x in project.languages}
    shown = {x.rendered for x in project.sites}  # What a site shows is compared with the pages that are written.
    for source in project.sources:
        for path in names.pages.get(source.id, ()) if source.role in ROLES and source.id not in shown else ():
            found.setdefault(files.language_of(source, path, project.languages[0]), []).append((source.id, path))
    return found


def summed(project: Project, names: Names, rows: Iterable[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """One line for each language: how many pages the main one has, how many of them have a page in the other one, and how many pages in the other one are left."""
    rows, by_language = list(rows), spoken(project, names)
    main = project.languages[0]
    result = []
    for tag in project.languages[1:]:
        if not (own := by_language[tag]):
            continue
        paired, versions = ({x for row in rows if row["language"] == tag for x in row[key]} for key in ("_paired", "_versions"))
        first = by_language[main]
        lacking = [x for x in first if x not in paired]
        result.append({"original": main, "language": tag, "originals": len(first), "pages": len(own), "paired": len(paired), "without": len(lacking), "alone": len(alone := [x for x in own if x not in versions]),
                       "lacking": [{"source": s, "path": p} for s, p in lacking[:SHOWN]], "extra": [{"source": s, "path": p} for s, p in alone[:SHOWN]]})
    return result


def bare(rows: Iterable[Mapping[str, Any]]) -> list[dict[str, Any]]:
    return [{k: v for k, v in x.items() if not k.startswith("_")} for x in rows]


def told(project: Project, names: Names) -> dict[str, Any]:
    """What is compared with each other now, by the project file. `declared` is true if somebody decided about it, also with the answer that nothing belongs together."""
    rows = covered(project, names)
    return {"declared": project.apart or bool(project.translations), "languages": summed(project, names, rows), "rows": bare(rows), "more": names.more, "unknown": names.unknown}


def captured(project: Project, views: Mapping[str, View]) -> dict[str, Any] | None:
    """The same for the pages as they were captured last, as far as somebody has to know it: a project in several languages of which not every page is compared. Nothing if the pages are in one language."""
    if len(project.languages) < 2:
        return None
    names = Names({s.id: tuple(p for p in sorted(views[s.id].entries) if views[s.id].is_document(p)) for s in project.sources if s.role in ROLES and s.id in views})
    found = told(project, names)
    return {"declared": found["declared"], "apart": project.apart, "pairs": [{k: v for k, v in x.items() if k not in ("lacking", "extra")} for x in found["languages"] if x["originals"]]} if any(x["originals"] for x in found["languages"]) else None


def not_compared(found: Mapping[str, Any] | None) -> list[str]:
    """Languages whose pages are compared with no page of the main one, although nobody said that they do not belong together."""
    return [x["language"] for x in found["pairs"] if not x["paired"]] if found and not found["apart"] else []


# What the names tell ---------------------------------------------------------------------------------------

def proposed(project: Project, names: Names) -> naming.Found:
    """Pairs that the project file does not have yet, and patterns for pages whose names tell a language that the source does not know."""
    left = {k: set(v) for k, v in names.pages.items()}
    for row in covered(project, names):
        for side in ("_paired", "_versions"):
            for source, path in row[side]:
                left[source].discard(path)
    folders = {ruling: [naming.Folder(s.id, tuple(p for p in names.pages[s.id] if p in left[s.id]), s.language) for s in project.sources if names.pages.get(s.id) and (s.role not in ROLES) == ruling] for ruling in (False, True)}
    found = naming.propose(folders[False], project.languages)
    found.locales |= naming.propose(folders[True], project.languages).locales
    taken = {x.id.casefold() for x in project.translations}
    for row in found.rows:
        stem, number = row["id"], 2
        while row["id"].casefold() in taken:
            row["id"], number = f"{stem}-{number}", number + 1
        taken.add(row["id"].casefold())
    return found


def better_first(project: Project, names: Names) -> str:
    """The language that has to be the main one so that names belong together, if they do not as it is. What has no sign counts as the main language, and with `x` and `ar/x` that is not Arabic."""
    for tag in project.languages[1:]:
        order = tuple(sorted(project.languages, key=lambda x: x != tag))
        if proposed(replace(project, languages=order, sources=tuple(replace(s, locales={}) for s in project.sources), translations=()), names).rows:
            return tag
    return ""


def edits_of(project: Project, names: Names, found: naming.Found) -> list[dict[str, Any]]:
    """The proposal as changes of the project file, as `kazproof settings change --edit` takes them."""
    edits: list[dict[str, Any]] = [{"at": "translations", "remove": True}] if project.apart and found.rows else []
    for index, source in enumerate(project.sources):
        for tag, patterns in found.locales.get(source.id, {}).items():
            known, pages = list(source.locales.get(tag, ())), names.pages.get(source.id, ())
            new = [x for x in patterns if x not in known and any(select.matches(x, p) and files.language_of(source, p, project.languages[0]) != tag for p in pages)]
            if new:
                edits.append({"at": f"sources[{index}].locales.{tag}", "to": list(dict.fromkeys([*(known or usual(tag)), *new]))})
    return [*edits, *({"at": "translations", "add": row} for row in found.rows)]


def _glob(pattern: str) -> str:
    """The same paths for `locales`, where `*` stays inside of one folder."""
    parts = []
    for part in pattern.split("/"):
        if part.startswith(f"{{{PAGE}}}"):
            parts.append("**")
        parts.append(re.sub(r"\{[a-z]+\}", "*", part))
    return "/".join(parts)


def missing_locales(project: Project, names: Names) -> list[dict[str, Any]]:
    """Versions that the project file names and that their source would read in another language. The changes that let it read them right."""
    wanted: dict[tuple[str, str], list[str]] = {}
    for spec in project.translations:
        if not names.pages.get(spec.versions) or not (source := next((s for s in project.sources if s.id == spec.versions), None)):
            continue
        there = set(names.pages[spec.versions])
        for place in places(spec, spec.pages, names.pages.get(spec.source, ()), there):
            if place.path not in there or files.language_of(source, place.path, project.languages[0]) == place.language:
                continue
            known = wanted.setdefault((spec.versions, place.language), [])
            if not any(select.matches(x, place.path) for x in known):
                known.append(next((x for w in spec.pages if select.matches(x := _glob(fill(w.version, {**{f: f"{{{f}}}" for f in fields(w.version)}, LANG: spec.name(place.language)})), place.path)), place.path))
    return [{"at": f"sources[{n}].locales.{tag}", "to": list(dict.fromkeys([*(s.locales.get(tag) or usual(tag)), *patterns]))} for (ident, tag), patterns in wanted.items() for n, s in enumerate(project.sources) if s.id == ident]


def lines_of(languages: Sequence[Mapping[str, Any]], rows: Sequence[Mapping[str, Any]]) -> list[str]:
    """The same for the console. The numbers are those of the window."""
    lines = []
    for x in languages:
        lines.append(f"{count(x['originals'], 'page')} in {x['original']}, {x['paired']} with a page in {x['language']}, {x['without']} without" + (f", and {count(x['alone'], 'page')} in {x['language']} that belong{'s' if x['alone'] == 1 else ''} to none" if x["alone"] else ""))
        lines += [f"  {a['source']}/{e['original']}  and  {a['versions']}/{e['version']}" for a in rows if a["language"] == x["language"] for e in a["examples"][:2]]
        lines += [f"  without: {p['source']}/{p['path']}" for p in x["lacking"][:3]] if x["paired"] else []
    return lines

