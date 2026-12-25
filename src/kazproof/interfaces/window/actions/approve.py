"""Actions of the area `approve`: states that somebody approved, and the care of what a project has stored."""
from __future__ import annotations

from collections.abc import Callable, Mapping
import json
from pathlib import Path
import re
from typing import Any

from ....app.approving import LABELS
from ....app.outcome import Outcome, printable
from ....domain.errors import Conflict, InvalidInput
from ....storage.blobs import write_atomic
from . import IDENT, PROJECT, Action, Context, name, option, words

Given = Mapping[str, Any]
NOTE = "backups.json"  # in the folder for settings: where this person last saved each project
_RESERVED = re.compile(r"(con|prn|aux|nul|com[0-9¹²³]|lpt[0-9¹²³]|conin\$|conout\$)(\..*)?", re.IGNORECASE)


# Folders that a person names ----------------------------------------------------------------------------------------

def place(text: str) -> Path:
    """A folder on this computer that is there, with its whole path. A path of another computer would open a connection."""
    path = Path(text.strip())
    if "\0" in text or printable(text) != text or not path.is_absolute() or path.drive.startswith("\\") or ".." in path.parts:
        raise InvalidInput("choose the folder with its whole path on this computer")
    if not path.is_dir():
        raise InvalidInput("there is no such folder")
    return path


def fresh(given: Given) -> Path:
    """A new folder in one that is there. The command itself refuses one that exists."""
    text, folder = given["name"].strip(), place(given["folder"])
    if not text or len(text) > 120 or printable(text) != text or re.search(r'[\\/:*?"<>|\0]', text) or text.endswith(".") or text in (".", "..") or _RESERVED.fullmatch(text):
        raise InvalidInput("this cannot be the name of a folder")
    return folder / text


def _notes(context: Context) -> dict[str, Any]:
    """Only a help for the memory. A damaged file costs nothing else."""
    try:
        found = json.loads((context.home.place / NOTE).read_text(encoding="utf-8"))
        return {k: v for k, v in found.items() if isinstance(v, dict) and set(map(type, v.values())) <= {str, int} and v.keys() == {"folder", "at", "events"}}
    except (OSError, ValueError, AttributeError, RecursionError):
        return {}


# Approved states ----------------------------------------------------------------------------------------------------

def _status(context: Context) -> Mapping[str, Any]:
    return context.run("workspace", "status", PROJECT).result


def _freeze(context: Context, given: Given) -> Outcome:
    """The state that the last check left, and not one of another day."""
    if (moment := _status(context)["evaluated"]) is None:
        raise Conflict("nothing was checked yet, so there is nothing to freeze")
    return context.run("baseline", "freeze", PROJECT, option("--as-of", moment), option("--reason", given.get("reason", "").strip()), option("--actor", context.actor))


def _compare(context: Context, given: Given) -> Outcome:
    return context.run("baseline", "compare", PROJECT, option("--with", given["earlier"]), "--limit=100")


def _promote(context: Context, given: Given) -> Outcome:
    return context.run("baseline", "promote", PROJECT, name(given["id"]), option("--approver", given["approver"]), option("--label", given["label"]),
                       *(option(f"--{k}", given[k]) for k in ("until", "reason") if given.get(k)))


def _rollback(context: Context, given: Given) -> Outcome:
    return context.run("baseline", "rollback", PROJECT, *([name(given["id"])] if given.get("id") else []), option("--reason", given["reason"]), option("--actor", context.actor))


# Care ---------------------------------------------------------------------------------------------------------------

def _about(context: Context, given: Given) -> Mapping[str, Any]:
    note = _notes(context).get(given["project"])
    return {**_status(context), "backup": {**note, "there": (Path(note["folder"]) / "backup.json").is_file()} if note else None, "project_folder": str(context.config.parent)}


def _backup(context: Context, given: Given) -> Mapping[str, Any]:
    target = fresh(given)
    done = context.run("workspace", "backup", PROJECT, name(str(target))).result
    looked = context.run("workspace", "saved", PROJECT, name(str(target))).result
    notes = {**_notes(context), given["project"]: {"folder": str(target), "at": done["created_at"], "events": done["events"]}}
    try:
        write_atomic(context.home.place / NOTE, json.dumps(notes, ensure_ascii=False, indent=1).encode("utf-8"))
    except OSError:
        pass  # The backup is there. Only the window will not remember where.
    return {"folder": str(target), "saved": done, "looked": looked}


def _exchange(context: Context, given: Given) -> Mapping[str, Any]:
    """The history as one file for another KazProof or another program. The command itself refuses a file that is there already."""
    try:
        target = fresh({**given, "name": given["name"].strip().removesuffix(".zip")})
    except InvalidInput as problem:
        raise InvalidInput(str(problem).replace("name of a folder", "name of a file")) from None
    target = target.with_name(f"{target.name}.zip")
    return {"file": str(target), "exported": context.run("export", PROJECT, name(str(target))).result}


def _trial(context: Context, given: Given) -> Mapping[str, Any]:
    """The backup is put together elsewhere and checked there. The project is only read."""
    source, target = place(given["backup"]), fresh(given)
    state = option("--state-dir", target)
    done = context.run("workspace", "restore", PROJECT, name(str(source)), state).result
    return {"folder": str(target), "restored": done, "checked": context.run("workspace", "check", PROJECT, state).result}


def _with(*command: str, key: str = "backup", more: tuple[str, ...] = ()) -> Callable[[Context, Given], Outcome]:
    """A command that works with a backup."""
    return lambda context, given: context.run(*command, PROJECT, name(str(place(given[key]))), *more)


def _paged(command: str) -> Callable[[Context, Given], Outcome]:
    return lambda context, given: context.run(command, PROJECT, *(option(f"--{k}", given[k]) for k in ("limit", "before") if k in given))


def _runs(context: Context, given: Given) -> Mapping[str, Any]:
    """Without the results, which can be large and which the page does not show."""
    found = _paged("runs")(context, given).result
    return {**found, "runs": [_short(x) for x in reversed(found["runs"])]}


def _run(context: Context, given: Given) -> Mapping[str, Any]:
    found = context.run("runs", PROJECT, name(given["id"])).result
    return {**found, "run": _short(found["run"])}


def _short(run: Given) -> dict[str, Any]:
    stats = run["stats"] if isinstance(run["stats"], Mapping) else {}
    return {k: run[k] for k in ("id", "operation", "status", "started_at", "finished_at", "attempt", "engine", "diagnostics")} | {"moment": stats.get("moment"), "answers": stats.get("assessed")}


STATE, REASON = words("ID of a frozen state or of an approval"), words("why, for the history")
FOLDER, NEW, BACKUP = words("whole path of a folder that is there"), words("name of the new folder in it"), words("whole path of the folder of a backup")
LIMIT = {"type": "integer", "description": "at most this many"}


def _plain(*command: str) -> Callable[[Context, Given], Outcome]:
    return lambda context, given: context.run(*command)


ACTIONS: tuple[Action, ...] = (
    Action("approve.list", "Frozen states and approvals", IDENT, _plain("baseline", "list", PROJECT)),
    Action("approve.freeze", "Keep the state of the last check", {**IDENT, "reason": REASON}, _freeze, long=True),
    Action("approve.verify", "Prove that a frozen state was not altered, and tell what is open in it", {**IDENT, "id": STATE}, lambda c, g: c.run("baseline", "verify", PROJECT, name(g["id"])), ("id",), long=True),
    Action("approve.compare", "What the last check found that was not so in an earlier state", {**IDENT, "earlier": STATE}, _compare, ("earlier",), long=True),
    Action("approve.promote", "Approve a frozen state", {**IDENT, "id": STATE, "approver": words("who approves"), "label": {"type": "string", "enum": list(LABELS)}, "until": words("end in UTC"), "reason": REASON},
           _promote, ("id", "approver", "label"), long=True),
    Action("approve.rollback", "Take the newest approval back", {**IDENT, "id": words("the approval to return to"), "reason": REASON}, _rollback, ("reason",), long=True),
    Action("care.about", "In which form the state is, how large, what can be removed, and the last backup from this window", IDENT, _about, ("project",)),
    Action("care.backup", "Write a backup into a new folder and look at it", {**IDENT, "folder": FOLDER, "name": NEW}, _backup, ("project", "folder", "name"), long=True),
    Action("care.exchange", "Write the whole history into one file for another KazProof or another program", {**IDENT, "folder": FOLDER, "name": words("name of the new file in it")}, _exchange, ("project", "folder", "name"), long=True),
    Action("care.look", "What a backup holds, and whether it is complete", {**IDENT, "backup": BACKUP}, _with("workspace", "saved"), ("backup",), long=True),
    Action("care.trial", "Put a backup together in a new folder and check it there. The project does not change", {**IDENT, "backup": BACKUP, "folder": FOLDER, "name": NEW}, _trial, ("backup", "folder", "name"), long=True),
    Action("care.restore", "Put a backup in the place of the present state, which is kept", {**IDENT, "backup": BACKUP}, _with("workspace", "restore", more=("--aside",)), ("backup",), long=True),
    Action("care.swap", "Put a former state back", {**IDENT, "name": words("name of the former state")}, lambda c, g: c.run("workspace", "swap", PROJECT, name(g["name"])), ("name",), long=True),
    Action("care.anew", "Begin with an empty state and keep the present one", IDENT, lambda c, g: c.run("init", PROJECT, "--aside", option("--actor", c.actor)), long=True),
    Action("care.check", "Check the whole state", IDENT, _plain("workspace", "check", PROJECT), long=True),
    Action("care.rebuild", "Write the indexes again", IDENT, _plain("workspace", "rebuild", PROJECT), long=True),
    Action("care.repair", "Bring missing or altered content back from a backup", {**IDENT, "backup": BACKUP}, _with("workspace", "repair"), ("backup",), long=True),
    Action("care.upgrade", "Convert the state to the format of this version", IDENT, _plain("workspace", "upgrade", PROJECT), long=True),
    Action("care.tidy", "Remove what can be removed, by its names", {**IDENT, "names": {"type": "array", "items": words("a name that care.about told")}}, lambda c, g: c.run("workspace", "tidy", PROJECT, *map(name, g["names"])), ("names",), long=True),
    Action("care.history", "Stored changes, the newest first", {**IDENT, "limit": LIMIT, "before": {"type": "integer", "description": "only changes before this number"}}, _paged("history")),
    Action("care.change", "One change with what it wrote", {**IDENT, "number": {"type": "integer", "description": "its number"}}, lambda c, g: c.run("history", PROJECT, name(str(g["number"]))), ("number",)),
    Action("care.runs", "Runs, the newest first", {**IDENT, "limit": LIMIT, "before": words("ID of a run, only what began before it")}, _runs),
    Action("care.run", "One run with the changes that were stored meanwhile", {**IDENT, "id": words("ID of the run")}, _run, ("id",)),
)
