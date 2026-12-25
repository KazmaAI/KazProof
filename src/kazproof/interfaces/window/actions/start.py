"""Actions of the area `start`: projects and this person, a new check, the folders of this computer, an earlier audit."""
from __future__ import annotations

from collections import Counter
from collections.abc import Mapping
import os
from pathlib import Path
import stat
import sys
from typing import Any

from ....app import listing, starting
from ....app.following import evaluated
from ....app.outcome import Outcome
from ....app.overview import TROUBLE
from ....app.workspace import open_store
from ....domain.errors import InvalidInput, KazProofError
from ....permissions import Permissions, load_permissions
from ....project import Project, load_project
from ....sources import local, naming
from ....storage import database
from .. import clouds
from . import IDENT, PROJECT, Action, Context, name, option, words

SHOWN = 1000  # entries of one folder
ENDINGS = {"folders": (), "projects": (".toml",), "archives": (".zip",)}  # files that the picker names besides folders
AUDITS = ("archive.json", "claims.jsonl", "export.json")  # one of them tells that a folder can be imported
GAPS, REASONS = 8, 3  # what could not be read, as examples, and why for each of them


def _projects(context: Context, given: Mapping[str, Any]) -> Mapping[str, Any]:
    return {"projects": context.home.projects(), "person": context.home.person, "language": context.home.language, "look": context.home.look, "lost": bool(context.home.problem)}


def _find(context: Context, given: Mapping[str, Any]) -> Mapping[str, Any]:
    """Which project file a person means who pasted a path. `problem` is one of the obstacles, or `none` for a folder without a project and `broken` for a file that is none."""
    path, told = Path(given["path"]), {"path": "", "problem": "", "detail": ""}
    if not path.is_absolute():
        return {**told, "problem": "relative"}
    found = starting.reached(path)
    if isinstance(found, Path):
        path = found / starting.FILE
        if not local.there(path):
            return {**told, "problem": "none"}
    elif found.kind != "file":
        return {**told, "problem": found.kind}
    try:
        load_project(path)
    except KazProofError as error:
        return {**told, "problem": "broken", "detail": str(error)}
    return {**told, "path": str(path)}


def _open(context: Context, given: Mapping[str, Any]) -> Mapping[str, Any]:
    path = Path(given["path"])
    if not path.is_absolute():
        raise InvalidInput("choose the project file with its whole path")
    if path.drive.startswith("\\"):  # Before anything asks the other computer.
        raise InvalidInput("expected local project file")
    return context.home.remember(path)


def _forget(context: Context, given: Mapping[str, Any]) -> Mapping[str, Any]:
    context.home.forget(given["project"])
    return {}


def _settings(context: Context, given: Mapping[str, Any]) -> Mapping[str, Any]:
    context.home.set(**given)
    return {"person": context.home.person, "language": context.home.language, "look": context.home.look}


def _state(context: Context, given: Mapping[str, Any]) -> Mapping[str, Any]:
    """Whether a project can be worked with, and where its folders lie. `problem` is gone, broken, permissions or folders. `made` means that it has a database, `begun` that everything was evaluated once."""
    config, told = context.config, {"problem": "", "detail": "", "made": False, "begun": False, "folders": []}
    if not local.there(config):
        return {**told, "problem": "gone"}
    try:
        project = load_project(config)
        told["made"] = (project.state / database.FILE).is_file()  # `kazproof new` does it, so it does not say that anything was read.
        if told["made"]:
            with open_store(project) as store:
                told["begun"] = evaluated(store) is not None
    except KazProofError as error:
        return {**told, "problem": "broken", "detail": str(error)}
    try:
        allowed = _allowed(context, project)
    except KazProofError as error:
        allowed, told = None, {**told, "problem": "permissions", "detail": str(error)}
    names = _called(project, allowed)
    told["folders"] = rows = [{**_row(project, s, allowed), "name": names[s.id]} for s in project.sources if s.elsewhere or s.kind in ("files", "html")]
    return {**told, "problem": told["problem"] or ("folders" if any(x["problem"] for x in rows) else "")}


def _called(project: Project, allowed: Permissions | None) -> dict[str, str]:
    """What a person calls each source: its folder, which they know, and not the ID, which the program made. Two folders with one name have the ID beside it. This is only for the window, because a report must not hold names of folders of this computer."""
    found = {s.id: Path(row["path"]).name if (row := _row(project, s, allowed, look=False))["path"] else "" for s in project.sources}
    alike = Counter(x.casefold() for x in found.values())
    return {k: k if not x else f"{x} ({k})" if alike[x.casefold()] > 1 and x != k else x for k, x in found.items()}


def _names(context: Context, given: Mapping[str, Any]) -> Mapping[str, Any]:
    """Nothing for a project that cannot be read. The page itself tells what is wrong with it."""
    try:
        project = load_project(context.config)
    except KazProofError:
        return {"names": {}}
    try:
        return {"names": _called(project, _allowed(context, project))}
    except KazProofError:
        return {"names": _called(project, None)}


def _allowed(context: Context, project: Project) -> Permissions | None:
    place = context.home.permissions(context.config)
    return load_permissions(place, project.project, context.config.parent) if place else None


def _row(project: Project, source: Any, allowed: Permissions | None, look: bool = True) -> dict[str, Any]:
    named = {x.source: x.path for x in allowed.folders} if allowed else {}
    path = named.get(source.id) if source.elsewhere else source.root
    problem = "" if not look else "unnamed" if path is None else found.kind if isinstance(found := starting.reached(path), starting.Obstacle) else ""
    return {"source": source.id, "decides": source.role not in ("publication", "translation"), "elsewhere": source.elsewhere, "path": str(path or ""), "problem": problem}


# The folders of this computer ---------------------------------------------------------------


def _usual() -> dict[str, Path]:
    """Folders that everybody knows by name. Windows lets people move them, and its registry says where to."""
    home = Path.home()
    found = {"home": home, "desktop": home / "Desktop", "documents": home / "Documents", "downloads": home / "Downloads"}
    if sys.platform == "win32":
        import winreg
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders") as key:
                for name, value in (("desktop", "Desktop"), ("documents", "Personal"), ("downloads", "{374DE290-123F-4565-9164-39C4925E467B}")):
                    try:
                        found[name] = Path(os.path.expandvars(winreg.QueryValueEx(key, value)[0]))
                    except OSError:
                        continue
        except OSError:
            pass
    return found


def _drives() -> list[Path]:
    """Drives of Windows by their letters. None of them is asked whether it is there, because one that is not connected answers late."""
    if sys.platform != "win32":
        return [Path("/")]
    import ctypes
    letters = ctypes.windll.kernel32.GetLogicalDrives()
    return [Path(f"{chr(65 + n)}:/") for n in range(26) if letters >> n & 1]


def _places() -> list[dict[str, str]]:
    usual = [(kind, path) for kind, path in _usual().items() if not path.drive.startswith("\\") and path.is_dir()]
    return [*({"kind": kind, "name": path.name, "path": str(path)} for kind, path in usual), *({"kind": "drive", "name": path.drive or str(path), "path": str(path)} for path in _drives())]


def _listed(context: Context, given: Mapping[str, Any]) -> Mapping[str, Any]:
    """One folder with the folders in it, and with files only if they can be chosen here. What is in a file is never read."""
    endings, places = ENDINGS[given.get("show", "folders")], _places()
    told: dict[str, Any] = {"path": "", "up": "", "name": "", "problem": "", "chosen": "", "entries": [], "hidden": 0, "more": 0, "places": places, "audit": False}
    path = Path(given["path"]) if given.get("path") else Path(places[0]["path"])
    if not path.is_absolute():
        return {**told, "problem": "relative"}
    found = starting.reached(path)
    if given.get("near") and isinstance(found, starting.Obstacle) and found.kind == "missing":
        found = next((x for x in map(starting.reached, path.parents) if isinstance(x, Path)), found)
    if isinstance(found, starting.Obstacle) and found.kind == "file" and path.suffix.lower() in endings:
        told["chosen"], found = str(path), starting.reached(path.parent)
    if isinstance(found, starting.Obstacle):
        return {**told, "path": str(path), "problem": found.kind}
    told |= {"path": str(found), "name": found.name or str(found), "up": str(found.parent) if found.parent != found else "", "audit": ".zip" in endings and _is_audit(found)}
    entries: list[dict[str, Any]] = []
    try:
        with os.scandir(found) as listing:
            for item in listing:
                if (row := _entry(item, endings)) is None:
                    continue
                if row.pop("hidden"):
                    told["hidden"] += 1
                else:
                    entries.append(row)
    except OSError:
        return {**told, "problem": "closed"}
    entries.sort(key=lambda x: (x["kind"] != "folder", x["name"].casefold(), x["name"]))
    return {**told, "entries": entries[:SHOWN], "more": max(0, len(entries) - SHOWN)}


def _is_audit(folder: Path) -> bool:
    """Whether a folder holds an earlier audit or an export, by the names of its files."""
    try:
        return any(local.there(folder / x) for x in AUDITS)
    except OSError:
        return False


def _entry(item: os.DirEntry[str], endings: tuple[str, ...]) -> dict[str, Any] | None:
    """A folder or a file that can be chosen. A name that no request could bring back counts as hidden."""
    try:
        info = item.stat(follow_symlinks=False)
        marks = getattr(info, "st_file_attributes", 0)
        link = starting.is_link(info)
        folder = bool(marks & stat.FILE_ATTRIBUTE_DIRECTORY) if marks else item.is_dir()  # Windows knows it without following a link.
    except OSError:
        return None
    if not folder and not item.name.lower().endswith(endings or ("\0",)):
        return None
    hidden = item.name.startswith(".") or bool(marks & (stat.FILE_ATTRIBUTE_HIDDEN | stat.FILE_ATTRIBUTE_SYSTEM)) or any("\ud800" <= c <= "\udfff" for c in item.name)
    project = folder and not link and ".toml" in endings and local.there(Path(item.path) / starting.FILE)
    return {"name": item.name, "path": item.path, "kind": "folder" if folder else "file", "link": link, "project": project, "hidden": hidden, "audit": folder and not link and ".zip" in endings and _is_audit(Path(item.path))}


def _results(context: Context, given: Mapping[str, Any]) -> Mapping[str, Any]:
    """Where the results of a check can lie, and which service copies the folder that somebody chose for them."""
    home, place = _usual()["home"], given.get("place", "")
    known = clouds.known(home)
    found = clouds.proposed(home, [x for x in map(Path, given.get("folders", ())) if x.is_absolute()], Path(last) if (last := context.home.results) else None, known)
    return {"place": str(found or ""), "cloud": clouds.service(Path(place), known) if Path(place).is_absolute() else ""}


def _look(context: Context, given: Mapping[str, Any]) -> Mapping[str, Any]:
    """What a folder holds that was chosen for documents, by the names of its files."""
    path = Path(given["path"])
    found = starting.reached(path) if path.is_absolute() else None
    if not isinstance(found, Path):
        return {"path": str(path), "problem": found.kind if found else "relative"}
    return {"path": str(found), "problem": "", "link": found != path, "language": naming.language_of_folder(found.parts), **starting.counted(found)}


# A new check ---------------------------------------------------------------------------------


def _pairs(context: Context, given: Mapping[str, Any]) -> Mapping[str, Any]:
    """Which documents belong together in two languages by their names. The person answers on the page, and the answer goes into the command that makes the project."""
    folders = [[starting.Place(Path(x["path"]), x.get("language") or None, tuple(x.get("without", ()))) for x in given.get(part, ())] for part in ("documents", "deciding")]
    if any(not x.path.is_absolute() for part in folders for x in part):
        raise InvalidInput("name each folder with its whole path")
    return starting.paired(*folders, given["languages"])


FOLDERS = {"type": "array", "description": "folders that are only read, in the order in which they were chosen", "items": {
    "type": "object", "properties": {"path": words("whole path"), "language": words("language of everything in it, or empty if names of folders and files tell it"),
                                     "without": {"type": "array", "description": "folders in it that are left out, such as an archive", "items": words("path in this folder")}}, "additionalProperties": False, "required": ["path"]}}
NEW = {"place": words("whole path of the folder in which the new one is made"), "name": words("name of the new folder"), "documents": FOLDERS, "deciding": FOLDERS,
       "languages": {"type": "array", "description": "languages of the documents, the main one first", "items": words("tag such as en")}, "pairs": {"type": "string", "enum": ["yes", "no"], "description": "whether documents in two languages that belong together by their names are compared"}, "example": {"type": "boolean", "description": "fill it with the invented library"}}


def _folders(given: Mapping[str, Any]) -> list[Path]:
    return [Path(x["path"]) for part in ("documents", "deciding") for x in given.get(part, ())]


def _against(context: Context, given: Mapping[str, Any]) -> tuple[list[starting.Obstacle], Path | None]:
    """What speaks against this choice, and the folder that would be made. The place can still be missing."""
    folders, place = _folders(given), None
    found = [starting.Obstacle("relative", x) for x in folders if not x.is_absolute()]
    if "place" in given:
        above, called = Path(given["place"]), given.get("name", "").strip()
        if not above.is_absolute():
            found.append(starting.Obstacle("relative", above))
        elif called in ("", ".", "..") or Path(called).name != called:
            found.append(starting.Obstacle("name", Path(called)))
        else:
            place = above / called
    return found or starting.obstacles(folders, place, context.home.permissions_place(place / starting.FILE) if place and folders else None), place


def _command(context: Context, given: Mapping[str, Any], folder: Path, permissions: Path) -> list[str]:
    told = ["new", name(str(folder)), option("--actor", context.actor)]
    if given.get("example"):
        return [*told, "--example"]
    for flag, part in (("--documents", "documents"), ("--decided-by", "deciding")):
        told += [option(flag, f"{x['language']}={x['path']}" if x.get("language") else x["path"]) for x in given.get(part, ())]
    told += [option("--exclude", Path(x["path"]) / y) for part in ("documents", "deciding") for x in given.get(part, ()) for y in x.get("without", ())]
    return [*told, *(option("--language", x) for x in given.get("languages", ())), *([option("--pairs", given["pairs"])] if given.get("pairs") else []), *([option("--permissions", permissions)] if _folders(given) else [])]


def _planned(context: Context, given: Mapping[str, Any]) -> Mapping[str, Any]:
    """Nothing is written. With a place the program itself says whether it would make this."""
    found, folder = _against(context, given)
    told: dict[str, Any] = {"obstacles": [{"kind": x.kind, "path": str(x.path), "other": str(x.other or "")} for x in found], "folder": str(folder or ""), "project": "", "permissions": ""}
    if found or folder is None:
        return told
    permissions = context.home.permissions_place(folder / starting.FILE)
    outcome = context.run(*_command(context, given, folder, permissions.with_name(f"{permissions.stem}.planned.toml")), "--dry-run")
    return {**told, "project": outcome.result["project"], "permissions": str(permissions) if _folders(given) else ""}


def _new(context: Context, given: Mapping[str, Any]) -> Mapping[str, Any]:
    found, folder = _against(context, given)
    if found or folder is None:
        raise InvalidInput(str(found[0]) if found else "name the place of the new folder")
    context.home.set_aside(folder / starting.FILE)  # Left over from a project that lay here before.
    context.run(*_command(context, given, folder, context.home.permissions_place(folder / starting.FILE)))
    return context.home.remember(folder / starting.FILE, folder.parent)


def _first(context: Context, given: Mapping[str, Any]) -> Mapping[str, Any]:
    """Compare the documents, then evaluate what was read. Both are the commands that `kazproof new` names."""
    actor = option("--actor", context.actor)
    context.run("init", PROJECT, actor)
    compared = context.run("compare", PROJECT, actor)
    state = context.run("audit", PROJECT, "--no-snapshot", actor).result["state"]
    told = context.run("status", PROJECT).result
    waits = told["waiting"]  # The numbers of the overview and of the list in Review.
    differences = waits["kinds"].get("comparison", 0)
    judge = told["judge"]
    found = context.run("documents", PROJECT, *(option("--state", x) for x in TROUBLE), option("--limit", listing.MOST)).result
    deciding = {s.id for s in load_project(context.config).sources if s.role == "obligation"}
    files = [{"decides": x["source"] in deciding, "source": x["source"], "path": x["path"], "state": x["state"], "why": [y for n, y in enumerate(x["why"]) if y not in x["why"][:n]][:REASONS]} for x in found["documents"]]
    files.sort(key=lambda x: not x["decides"])  # A document that decides and that nobody could read is always named.
    own = lambda x: any(x["source"] == f["source"] and (x["subject"] == f["path"] or x["subject"].startswith(f"{f['path']} ")) for f in files)  # noqa: E731
    gaps = [x for x in ({k: str(x.get(k, "")) for k in ("source", "subject", "reason", "detail")} for x in compared.diagnostics if x.get("reason")) if not own(x)]
    return {"judge": judge["waiting"]["total"] if judge["on"] else 0, "points": waits["relations"], "repeated": len(compared.result["duplicates"]), "statements": sum(state["occurrences"].values()), "findings": waits["findings"], "differences": differences,
            "decide": waits["decide"], "questions": waits["decide"] - (waits["findings"] - waits["correct"] - waits["corrected"]) - differences, "files": [x for n, x in enumerate(files) if n < GAPS or x["decides"]], "unread": found["total"], "gaps": [] if found["left"] else gaps[:GAPS]}


def _permit(context: Context, given: Mapping[str, Any]) -> Outcome:
    """Say where the folders of a project lie. A permission file that does not fit this project is put aside and not changed."""
    if wrong := next((x["path"] for x in given["folders"] if not Path(x["path"]).is_absolute()), None):  # It would count from the folder in which KazProof was started, and nobody sees which one that is.
        raise InvalidInput(str(starting.Obstacle("relative", Path(wrong))))
    try:
        _allowed(context, load_project(context.config))
    except KazProofError:
        context.home.set_aside(context.config)
    return context.run("permit", PROJECT, *(option("--folder", f"{x['source']}={x['path']}") for x in given["folders"]), option("--permissions", context.home.permissions_place(context.config)))


def _import(context: Context, given: Mapping[str, Any], *more: str) -> Outcome:
    archive = Path(given["archive"])
    if not archive.is_absolute() or archive.drive.startswith("\\"):
        raise InvalidInput("choose the earlier audit with its whole path on a drive of this computer")
    maps = [option("--map", f"{space}={given[space]}") for space in ("documents", "evidence") if given.get(space)]
    maps += [option("--map", f"{x['name']}={x['source']}") for x in given.get("maps", ())]
    return context.run("import", PROJECT, name(str(archive)), *maps, *([option("--name", given["name"])] if given.get("name") else []), *(["--keep-local"] if given.get("keep") else []), option("--actor", context.actor), *more)


EARLIER = {**IDENT, "archive": words("whole path of the folder or ZIP file of the earlier audit"), "documents": words("source of this project that holds the documents of the earlier audit"),
           "evidence": words("source of this project that holds its evidence"),
           "maps": {"type": "array", "description": "where the paths lie that begin with a folder of the earlier audit, or that have a prefix", "items": {
               "type": "object", "properties": {"name": words("the beginning, such as Help/"), "source": words("source of this project, or a folder in it such as guide/old/")}, "additionalProperties": False, "required": ["name", "source"]}}, "name": words("name for an audit that does not name itself"), "keep": {"type": "boolean", "description": "leave out what was reviewed here since the last time"}}
ACTIONS = (
    Action("projects.list", "Projects that were opened before, and the settings of this person", {}, _projects),
    Action("projects.find", "Which project file lies at a path, or why there is none", {"path": words("whole path of a project file or its folder")}, _find, ("path",)),
    Action("projects.open", "Remember a project file and return its ID", {"path": words("whole path of the project file")}, _open, ("path",)),
    Action("projects.forget", "Leave a project out of the list. Nothing of it is deleted", {"project": words("ID of the project")}, _forget, ("project",)),
    Action("projects.state", "Whether a project can be worked with, and where its folders lie", IDENT, _state, ("project",)),
    Action("projects.names", "What a person calls each source of a project: the name of its folder", IDENT, _names, ("project",)),
    Action("projects.plan", "What speaks against a new check. Nothing is written", NEW, _planned),
    Action("projects.new", "Make the folder of a new check and remember it", NEW, _new, ("place", "name"), long=True),
    Action("projects.first", "Compare and evaluate the documents for the first time", IDENT, _first, ("project",), long=True),
    Action("folders.list", "The folders in a folder, and the files that can be chosen. Nothing is read in them", {"path": words("whole path, or nothing for the own folder"), "show": {"type": "string", "enum": list(ENDINGS)}, "near": {"type": "boolean", "description": "begin in the nearest folder that is there"}}, _listed),
    Action("folders.look", "How many documents a folder holds, by the names of its files", {"path": words("whole path of the folder")}, _look, ("path",)),
    Action("folders.results", "A place for the results of a check, and whether a cloud service copies the one that was chosen", {"folders": {"type": "array", "description": "whole paths of the folders with documents", "items": words("whole path")}, "place": words("whole path that somebody chose")}, _results),
    Action("folders.pairs", "Which documents in several languages belong together, by the names of their files", {k: NEW[k] for k in ("documents", "deciding", "languages")}, _pairs, ("documents", "languages")),
    Action("folders.permit", "Say where the sources outside of a project lie", {**IDENT, "folders": {"type": "array", "description": "folders with their sources", "items": {
        "type": "object", "properties": {"source": words("ID of the source"), "path": words("whole path")}, "additionalProperties": False, "required": ["source", "path"]}}}, _permit, ("project", "folders"), long=True),
    Action("import.try", "What an earlier audit would bring. Nothing is written", EARLIER, lambda context, given: _import(context, given, "--dry-run"), ("project", "archive"), long=True),
    Action("import.run", "Bring in an earlier audit", EARLIER, _import, ("project", "archive"), long=True),
    Action("person.set", "Name, language and look of this person",
           {"person": words("name for the history"), "language": {"type": "string", "enum": ["en", "ar"]}, "look": {"type": "string", "enum": ["system", "dark", "light"]}}, _settings),
)
