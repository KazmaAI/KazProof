"""Actions of the area `reports`: files for people and programs, and the settings of a project."""
from __future__ import annotations

import atexit
from collections import Counter, deque
from collections.abc import Mapping
from pathlib import Path
import re
import shutil
import tempfile
import threading
import time
from typing import Any
import zipfile

from ....app.dashboard import FOLDER
from ....app.outcome import Outcome
from ....app.reporting import FORMATS, LANGUAGES
from ....app.starting import name_of
from ....app.workspace import open_store
from ....domain import records as r
from ....domain.errors import KazProofError
from ....domain.wire import digest_bytes
from ....project import LIMIT, load_project
from ....report.view import SINCE
from ....storage import leftover
from ....storage.folder import LIST
from . import IDENT, PROJECT, Action, Context, option, words

KEPT = 20  # folders with files that were made for a download
DASHBOARD = "dashboard"
KINDS = (DASHBOARD, *FORMATS)
CHOICES = {"severity": r.SEVERITIES, "owner": r.OWNERS, "status": r.STATUSES, "since": SINCE, "question": r.QUESTIONS}


class Shelf:
    """Folders for files that a person takes along. They lie among the temporary files of this account and are gone when the window ends."""

    def __init__(self) -> None:
        self.lock, self.place, self.folders = threading.Lock(), None, deque[Path]()

    def folder(self) -> Path:
        with self.lock:
            if self.place is None:
                self.place = leftover.folder("window")
                atexit.register(shutil.rmtree, self.place, ignore_errors=True)
            made = Path(tempfile.mkdtemp(dir=self.place))
            self.folders.append(made)
            while len(self.folders) > KEPT:
                shutil.rmtree(self.folders.popleft(), ignore_errors=True)
            return made


SHELF = Shelf()


# Reports -----------------------------------------------------------------------------------

STORED = ("needs kazproof workspace upgrade", "is newer than this release", "is damaged")  # what is wrong with the stored data itself, which only the care of the project can settle
_KNOWN: dict[Path, tuple[tuple[Any, ...], dict[str, Any]]] = {}  # by project, what `_shown` said last


def _state(context: Context) -> tuple[Any, ...]:
    """Whatever decides what a report shows: the history, the rules, and the hour, because captures grow too old."""
    with open_store(load_project(context.config)) as store:
        return store.last_event(), str(store.mark), digest_bytes(context.config.read_bytes()), int(time.time() // 3600)


def _about(context: Context, given: Mapping[str, Any]) -> Mapping[str, Any]:
    """What a report would show now, and what can be chosen for it. Without a result that still holds, the reason."""
    try:
        state, known = _state(context), _KNOWN.get(context.config)
        if known is None or known[0] != state:
            known = _KNOWN[context.config] = state, _shown(context)
    except KazProofError as error:
        if any(x in str(error) for x in STORED):
            raise  # Another check would be refused as well, so the page must not ask for one.
        return {"ready": False, "reason": str(error)}
    told = dict(known[1])
    if context.home.permissions(context.config):
        allowed = context.run("settings", "show", PROJECT).result.get("allowed", {})  # What is wrong with it is told by the settings.
        told["audiences"] = [x["name"] for x in allowed.get("sharing", []) if not x["ended"]]
    return told


def _shown(context: Context) -> dict[str, Any]:
    """The summary of the whole report, which takes long in a large project."""
    shown = context.run("report", PROJECT).result["report"]
    frozen = context.run("baseline", "list", PROJECT).result["baselines"]
    outstanding = next((t["total"] for t in shown["totals"] if t["table"] == "outstanding"), 0)
    who = Counter(x["judged"] for x in shown["findings"])
    return {"ready": True, "judge": {"on": bool(shown.get("judge")), "rules": who["rules"], "ai": who["ai"], "person": who["person"]}, "moment": shown["moment"], "complete": shown["complete"], "waiting": shown["waiting"], "outstanding": outstanding, "open": len(shown["open"]), "since": shown["since"] and {k: shown["since"][k] for k in ("id", "created_at")},
            "not_read": Counter(x["detail"] or x["kind"] for x in shown["open"] if x["kind"] in ("gap", "unread")), "sources": [{k: x[k] for k in ("name", "role", "readers")} for x in shown["sources"]],
            "languages": sorted({x["language"] for x in shown["places"]}), "readers": sorted({x for s in shown["sources"] for x in s["readers"]}), "states": [{k: b.get(k) for k in ("id", "label", "created_at", "withheld")} for b in reversed(frozen)]}


def _make(context: Context, given: Mapping[str, Any]) -> Mapping[str, Any]:
    """The same command as in the console. Without `keep` the files go into a folder of their own, so nothing in the project is replaced."""
    kind, keep = given["kind"], given.get("keep", False)
    asked = ["dashboard", PROJECT] if kind == DASHBOARD else ["report", PROJECT, option("--format", kind)]
    asked += [option("--in", x) for x in given.get("languages", ())] + [option("--as", x) for x in given.get("readers", ())]
    if kind != DASHBOARD:
        asked += [option(f"--{k}", x) for k in (*CHOICES, "source", "language") for x in given.get(k, ())]
        asked += [option(flag, given[k]) for flag, k in (("--baseline", "baseline"), ("--compared-with", "compared")) if given.get(k)]
        if given.get("audience"):
            asked += [option("--for", given["audience"]), *(option("--permissions", x) for x in [context.home.permissions(context.config)] if x)]  # No report but this one takes it.
    made = SHELF.folder()
    if keep:  # Without --output the command itself refuses to mix files for others with those of the project.
        outcome, folder = context.run(*asked), load_project(context.config).reports / (FOLDER if kind == DASHBOARD else "")
    else:
        folder = made / "files"
        outcome = context.run(*asked, option("--output", folder))
    files = [_offered(context, folder / x) for x in outcome.result["manifest"]["files"]]
    title = outcome.result["manifest"]["project"]
    if not given.get("audience"):  # The name of the folder is nothing for others.
        title = name_of(title, context.config.parent.name)
    whole = made / f"{_name(title)}-{kind}.zip"
    _pack(whole, [folder / x for x in (*outcome.result["manifest"]["files"], LIST)])
    return {"kind": kind, "report": outcome.envelope(), "files": files, "whole": _offered(context, whole), "folder": str(folder) if keep else ""}


def _name(title: str) -> str:
    """The part of a title that can stand in the name of a file. The title for an audience is any text, also one that would lead to another folder."""
    return re.sub(r"[^\w.-]+", "-", title).strip("-.")[:80] or "report"


def _offered(context: Context, path: Path) -> dict[str, Any]:
    return {"name": path.name, "bytes": path.stat().st_size, "token": context.offer(path, path.name)}


def _pack(target: Path, files: list[Path]) -> None:
    """One file for all of them. The same files always give the same bytes."""
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as out:
        for path in files:
            about = zipfile.ZipInfo(path.name, (1980, 1, 1, 0, 0, 0))
            about.compress_type, about.external_attr = zipfile.ZIP_DEFLATED, 0o644 << 16
            out.writestr(about, path.read_bytes())


# Settings ----------------------------------------------------------------------------------

def _look(context: Context, given: Mapping[str, Any]) -> Mapping[str, Any]:
    """The project file with what this person allowed. A permission file with a mistake does not close the page."""
    return {**context.run("settings", "show", PROJECT).result, "path": str(context.config), "permission": str(context.home.permissions(context.config) or ""), "place": str(context.home.permissions_place(context.config))}


def _earlier(context: Context, given: Mapping[str, Any]) -> Mapping[str, Any]:
    found = context.run("settings", "show", PROJECT, option("--earlier", given["name"])).result
    return {k: found[k] for k in ("text", "problem")}


def _change(context: Context, given: Mapping[str, Any], *more: str) -> Outcome:
    was = option("--was", given["was"])
    if "edits" in given:
        return context.run("settings", "change", PROJECT, option("--edit", given["edits"]), was, *more)
    new = SHELF.folder() / "project.toml"
    new.write_bytes(given.get("text", "").encode("utf-8"))
    try:
        return context.run("settings", "change", PROJECT, option("--with", new), was, *more)
    finally:
        new.unlink()


def _try(context: Context, given: Mapping[str, Any]) -> Outcome:
    return _change(context, given, "--dry-run")


def _pairs(context: Context, given: Mapping[str, Any]) -> Mapping[str, Any]:
    """Which documents are compared in two languages, and what the names tell besides. With `edits`, what these changes would cover. Nothing is written."""
    return context.run("settings", "pairs", PROJECT, *([option("--edit", given["edits"])] if given.get("edits") else [])).result


def _languages(context: Context, given: Mapping[str, Any], *more: str) -> Outcome:
    """Documents that were read in the wrong language, and the main language with which most of them find their counterpart. An answer changes the project file."""
    chosen = [option("--read", f"{x['source']}/{x['path']}={x['language']}") for x in given.get("read", ())] + ([option("--main", given["main"])] if given.get("main") else [])
    return context.run("settings", "languages", PROJECT, *chosen, *(option("--order", x) for x in given.get("languages", ())), *([option("--was", given["was"])] if given.get("was") else []), *more)


def _apart(context: Context, given: Mapping[str, Any]) -> Outcome:
    return context.run("settings", "pairs", PROJECT, "--none", option("--was", given["was"]))


def _some(values: tuple[str, ...] | None, about: str) -> dict[str, Any]:
    return {"type": "array", "description": about, "items": {"type": "string", **({"enum": list(values)} if values else {})}}


CHANGED = {**IDENT, "was": words("digest of the file that the page shows"), "text": {**words("the whole new file"), "maxLength": LIMIT}, "edits": {**words("single changes as JSON, as in kazproof settings change"), "maxLength": LIMIT}}
ACTIONS: tuple[Action, ...] = (
    Action("reports.about", "What a report would show now, and what can be chosen for it", IDENT, _about, ("project",)),
    Action("reports.make", "Write a report or the dashboard, and offer the files", {
        **IDENT, "kind": {"type": "string", "enum": list(KINDS)}, "languages": _some(LANGUAGES, "languages of the files that people read"), "keep": {"type": "boolean", "description": "write into the folder of the project"},
        **{k: _some(v, f"only this {k}") for k, v in CHOICES.items()}, "source": _some(None, "only these sources"), "language": _some(None, "only what is written in these languages"),
        "readers": _some(None, "only what these people or groups may read"), "audience": words("an audience of the permission file"), "baseline": words("ID of a frozen state"), "compared": words("ID of a frozen state, or none"),
    }, _make, ("project", "kind"), long=True),
    Action("settings.look", "The project file, what it says and what this person allowed", IDENT, _look, ("project",)),
    Action("settings.earlier", "The text of an earlier version", {**IDENT, "name": words("its name")}, _earlier, ("project", "name")),
    Action("settings.try", "Check a change of the project file without writing it", CHANGED, _try, ("project", "was")),
    Action("settings.pairs", "Which documents are compared with each other in two languages, and which ones belong together by their names", {**IDENT, "edits": CHANGED["edits"]}, _pairs, ("project",)),
    Action("settings.languages", "Which documents were read in the wrong language, and what the change to another main language needs. Nothing is written", {**IDENT, "main": words("the main language to try"), "languages": _some(None, "all languages, if some are new or leave")}, lambda c, g: _languages(c, g, "--dry-run"), ("project",)),
    Action("settings.read", "Say in which language documents are read from now on, or which language is the main one", {**IDENT, "was": CHANGED["was"], "main": words("the new main language"), "read": {"type": "array", "description": "documents with their language", "items": {
        "type": "object", "properties": {"source": words("its source"), "path": words("its path in the source"), "language": words("tag such as en")}, "additionalProperties": False, "required": ["source", "path", "language"]}}}, _languages, ("project", "was"), long=True),
    Action("settings.apart", "Say that no document is the version of another one", {**IDENT, "was": CHANGED["was"]}, _apart, ("project", "was"), long=True),
    Action("settings.save", "Change the project file and keep the version before", CHANGED, _change, ("project", "was"), long=True),
)
