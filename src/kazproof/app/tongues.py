"""In which language each document is read: those for which it was the wrong one, a better main language, and the changes of the project file for both. Nothing is written without the answer of a person."""
from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import replace
import json
from pathlib import Path
from typing import Any

from ..domain import records as r
from ..domain.errors import InvalidInput
from ..domain.wire import digest_bytes
from ..permissions import load_permissions
from ..project import Project
from ..sources import files
from ..storage.store import Clock, Store, system_clock
from . import extracting, pairs, settings
from .outcome import Outcome, count
from .workspace import made, open_store

SHOWN = 500  # documents of one answer
FOLDERS = ("files", "html")  # sources whose names tell a language


def misread(store: Store, project: Project) -> list[dict[str, Any]]:
    """Documents that are not written in the language in which the last check read them. `next` is the language in which the next one reads them, after somebody changed the project."""
    known, found = {r.named_id("source", s.id): s for s in project.sources}, []
    for cover in store.heads("coverage", method=extracting.METHOD_COVERAGE):
        if cover.source in known and any(g.reason == "language" for g in cover.inaccessible):
            source = known[cover.source]
            found.append({"source": source.id, "path": cover.path, "decides": source.role == "obligation", "read": cover.language, "next": files.language_of(source, cover.path, project.languages[0])})
    return sorted(found, key=lambda x: (not x["decides"], x["source"], x["path"]))


def reading(project: Project, wanted: Mapping[tuple[str, str], str]) -> list[dict[str, Any]]:
    """The changes with which each of these documents is read in the language that somebody named. The whole path of a document counts before any pattern."""
    edits, languages = [], list(dict.fromkeys([*project.languages, *wanted.values()]))
    if len(languages) > len(project.languages):
        edits.append({"at": "languages", "to": languages})
    for index, source in enumerate(project.sources):
        mine = {path: tag for (ident, path), tag in wanted.items() if ident == source.id}
        if not mine:
            continue
        tables = {tag: [x for x in patterns if x not in mine] for tag, patterns in source.locales.items()}
        for tag in dict.fromkeys(mine.values()):
            tables[tag] = [*(tables.get(tag) or (() if tag == project.languages[0] or source.language else pairs.usual(tag))), *sorted(p for p, x in mine.items() if x == tag)]
        for tag, patterns in tables.items():
            if tuple(patterns) != source.locales.get(tag):
                edits.append({"at": f"sources[{index}].locales.{tag}", "to": patterns} if patterns else {"at": f"sources[{index}].locales.{tag}", "remove": True})
    if unknown := sorted({x for x, _ in wanted} - {s.id for s in project.sources}):
        raise InvalidInput(f"there is no source {unknown[0]} in this project")
    return edits


def ordered(project: Project, main: str, names: pairs.Names, languages: Sequence[str] = ()) -> list[dict[str, Any]]:
    """The changes that make another language the main one. The former one needs the signs of its documents from now on, or they are read in the new one. Descriptions of versions that rest on the former one go on with it."""
    former, wanted = project.languages[0], [main, *(x for x in languages or project.languages if x != main)]
    edits: list[dict[str, Any]] = [] if wanted == list(project.languages) else [{"at": "languages", "to": wanted}]
    if main != former:
        found = pairs.found_for(project, names, wanted)
        for index, source in enumerate(project.sources):
            if former in wanted and source.kind in FOLDERS and not source.language:
                has = source.locales.get(former, ())  # Somebody can have named single documents before. The signs of all the others are missing then as well.
                signs = list(dict.fromkeys([*has, *pairs.usual(former), *found.locales.get(source.id, {}).get(former, ())]))
                if len(signs) > len(has):
                    edits.append({"at": f"sources[{index}].locales.{former}", "to": signs})
        edits += [{"at": f"translations[{n}].original", "to": former} for n, x in enumerate(project.translations) if x.original == former and former in wanted and not all("{lang}" in w.written for w in (*x.pages, *x.catalogs))]
    fresh = [x for x in wanted[1:] if x not in project.languages]
    edits += [{"at": f"sources[{n}].locales.{tag}", "remove": True} for n, s in enumerate(project.sources) for tag in s.locales if tag not in wanted]
    return [*edits, *({"at": f"sources[{n}].locales.{tag}", "to": list(pairs.usual(tag))} for tag in fresh for n, s in enumerate(project.sources) if s.kind in FOLDERS and not s.language and tag not in s.locales)]


def languages(config: Path, *, permissions: Path | None = None, state_dir: Path | None = None, read: Iterable[tuple[str, str, str]] = (), main: str | None = None, order: Sequence[str] = (), was: str | None = None, dry_run: bool = False, clock: Clock = system_clock) -> Outcome:
    """Which documents were read in the wrong language, and what sets that right. Only `read` and `main` write something, and they are answers of a person."""
    if read and main:
        raise InvalidInput("choose --read or --main, one after the other")
    path = settings._place(config)
    raw = settings._unchanged(path, was)
    project = replace(settings.checked(raw, path.parent), **({"state": state_dir} if state_dir else {}))
    project = replace(project, permissions=load_permissions(permissions, project.project, path.parent)) if permissions else project
    found: list[dict[str, Any]] = []
    if made(project):
        with open_store(project, clock=clock) as store:
            names, found = pairs.names_of(project, clock, store), misread(store, project)
    else:
        names = pairs.names_of(project, clock)
    orders = pairs.orders(project, names)
    better = pairs.better(orders, project.languages[0])
    result: dict[str, Any] = {"file": path.name, "digest": digest_bytes(raw), "project": project.project, "languages": list(project.languages), "orders": orders, "first": better, "misread": found[:SHOWN], "total": len(found), "edits": [], "written": False}
    if read or main:
        edits = reading(project, {(source, place): tag for source, place, tag in read}) if read else ordered(project, main or "", names, order)
        after = settings._changed(raw, json.dumps(edits)) if edits else raw
        done = settings._changing(path, raw, after, dry_run, clock)
        return replace(done, command="settings languages", result={**result, **done.result, "edits": edits})
    lines = [f"Main language {project.languages[0]}" + (f", others {', '.join(project.languages[1:])}" if project.languages[1:] else "")]
    if better:
        lines.append(pairs.better_line(orders, project.languages[0], better) + f". Change it with --main {better}")
    lines += [f"{count(len(found), 'document')} read in the wrong language" + (". Name the right one with --read SOURCE/PATH=LANGUAGE, and check again" if found else ""),
              *(f"  {x['source']}/{x['path']}  read in {x['read']}" + (f", in {x['next']} by the next check" if x["next"] != x["read"] else "") for x in found[:SHOWN])]
    return Outcome("settings languages", result, lines, suppressed=max(0, len(found) - SHOWN))
