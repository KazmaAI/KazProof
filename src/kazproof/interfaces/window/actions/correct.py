"""Actions of the area `correct`: causes, corrections and their verification.

The program decides who may do what. An answer only tells it before the click, so that nobody is refused by surprise.
"""
from __future__ import annotations

from collections.abc import Iterable, Mapping
from pathlib import Path
import tempfile
from typing import Any

from ....app.grouping import WORKING
from ....app.outcome import Outcome
from ....domain import records as r
from ....domain.errors import InvalidInput
from ....domain.people import person, same_person
from ....domain.wire import digest
from ....storage import leftover
from . import IDENT, PROJECT, Action, Context, name, option, words

DONE = ("rejected", "verified")
_made: list[tempfile.TemporaryDirectory[str]] = []  # one folder for the patches that somebody downloads. It ends with the program


def _who(context: Context) -> str:
    """Whoever writes, approves or verifies needs a name of their own. Two people without one would look like one person, and one person like two."""
    if not context.home.person:
        raise InvalidInput("say who you are first. The history keeps the name, and nobody approves or verifies the own work")
    return option("--actor", context.home.person)


def _why(context: Context, given: Mapping[str, Any]) -> tuple[str, str]:
    return option("--reason", given["reason"]), _who(context)


def _told(given: Mapping[str, Any]) -> list[str]:
    """The words of a cause, as far as somebody wrote them."""
    return [option(f"--{k}", given[k]) for k in ("title", "mechanism", "remedy", "owner") if given.get(k)]


def _names(given: Iterable[str]) -> list[str]:
    return [name(x) for x in given]


# Reading ---------------------------------------------------------------------------------------------------------

def _mine(context: Context, fix: Mapping[str, Any]) -> dict[str, Any]:
    """`own` says that this person wrote a part of the correction, so somebody else approves and verifies it."""
    return {**fix, "own": person(context.home.person) in fix["editors"]}


def _current(fixes: list[dict[str, Any]]) -> dict[str, Any] | None:
    """The correction that somebody works on, or else the last one."""
    return min(fixes, key=lambda f: (f["status"] in DONE, f["status"] != "verified", f["id"]), default=None)


def _fixes(context: Context) -> list[dict[str, Any]]:
    return [_mine(context, f) for f in context.run("fix", "list", PROJECT, "--all").result["fixes"]]


def _partial(context: Context, row: Mapping[str, Any]) -> bool:
    """Whether this person took part in a dispute, which somebody else has to end."""
    return any(same_person(p["actor"], context.home.person) for p in row.get("positions", ()))


def _list(context: Context, given: Mapping[str, Any]) -> Mapping[str, Any]:
    found, fixes = context.run("group", "list", PROJECT, "--all").result, _fixes(context)
    known = context.run("status", PROJECT).result  # What has to happen before something can stand here.
    first = {"checked": known["check"] is not None, "decided": "statements" in known["outdated"], "differences": known["waiting"]["kinds"].get("comparison", 0)}
    return {"person": context.home.person, "first": first, "judge": known["judge"]["on"], "open": found["open"], "proposals": found["proposals"],
            "causes": [{**c, "partial": _partial(context, c), "fix": _current([f for f in fixes if f["cause"] == c["id"]])} for c in found["causes"]]}


def _cause(context: Context, given: Mapping[str, Any]) -> Mapping[str, Any]:
    found = context.run("group", "show", PROJECT, name(given["cause"])).result["cause"]
    fixes = [f for f in _fixes(context) if f["cause"] == found["id"]]
    return {"person": context.home.person, "cause": {**found, "partial": _partial(context, found), "own": any(f["own"] for f in fixes), "busy": any(f["status"] in WORKING for f in fixes), "fix": _current(fixes)}}


def _fix(context: Context, given: Mapping[str, Any]) -> Mapping[str, Any]:
    fix = context.run("fix", "show", PROJECT, name(given["fix"])).result["fix"]
    return {"person": context.home.person, "fix": _mine(context, fix)}


def _files(context: Context, given: Mapping[str, Any]) -> Mapping[str, Any]:
    """The patches as files. They lie in a temporary folder, because the page cannot name one."""
    if not _made:
        _made.append(tempfile.TemporaryDirectory(prefix=leftover.begins("window"), ignore_cleanup_errors=True))
    folder = Path(_made[0].name) / digest([str(context.config), given["fix"], given["revision"]])[:24]
    done = context.run("fix", "show", PROJECT, name(given["fix"]), option("--output", folder))
    return {"files": [{"name": x, "token": context.offer(folder / x, x)} for x in done.artifacts]}


# Causes ----------------------------------------------------------------------------------------------------------

def _confirm(context: Context, given: Mapping[str, Any]) -> Outcome:
    return context.run("group", "confirm", PROJECT, *_names(given["ids"]), *_told(given), *_why(context, given))


def _join(context: Context, given: Mapping[str, Any]) -> Outcome:
    return context.run("group", "join", PROJECT, name(given["cause"]), *_names(given["findings"]), *_why(context, given))


def _merge(context: Context, given: Mapping[str, Any]) -> Outcome:
    return context.run("group", "merge", PROJECT, *_names(given["causes"]), *_told(given), *_why(context, given))


def _split(context: Context, given: Mapping[str, Any]) -> Outcome:
    return context.run("group", "split", PROJECT, name(given["cause"]), *_names(given["findings"]), *_told(given), *_why(context, given))


def _withdraw(context: Context, given: Mapping[str, Any]) -> Outcome:
    return context.run("group", "withdraw", PROJECT, name(given["cause"]), *_why(context, given))


def _owner(context: Context, given: Mapping[str, Any]) -> Outcome:
    return context.run("group", "dispute" if given["dispute"] else "assign", PROJECT, name(given["cause"]), option("--owner", given["owner"]), *_why(context, given))


def _wait(context: Context, given: Mapping[str, Any]) -> Outcome:
    """Work that can wait until a day. Without a day it goes on now."""
    until = [option("--status", "deferred"), option("--until", f"{given['until']}T00:00:00Z")] if given.get("until") else [option("--status", "triaged")]
    return context.run("review", "triage", PROJECT, name(given["cause"]), *until, *_why(context, given))


# Corrections -----------------------------------------------------------------------------------------------------

def _propose(context: Context, given: Mapping[str, Any]) -> Outcome:
    own = [option("--words", f"{name(x['place'])}={x['text']}") for x in given.get("words", ())]
    return context.run("fix", "propose", PROJECT, name(given["cause"]), *own, *([option("--summary", given["summary"])] if given.get("summary") else []), _who(context))


def _approve(context: Context, given: Mapping[str, Any]) -> Outcome:
    return context.run("fix", "approve", PROJECT, name(given["fix"]), option("--revision", given["revision"]), *_why(context, given))


def _reject(context: Context, given: Mapping[str, Any]) -> Outcome:
    return context.run("fix", "reject", PROJECT, name(given["fix"]), option("--revision", given["revision"]), *_why(context, given))


def _applied(context: Context, given: Mapping[str, Any]) -> Outcome:
    return context.run("fix", "applied", PROJECT, name(given["id"]), *([option("--summary", given["summary"])] if given.get("summary") else []), _who(context))


def _verify(context: Context, given: Mapping[str, Any]) -> Outcome:
    return context.run("fix", "verify", PROJECT, name(given["fix"]), *(option("--inspected", name(x)) for x in given.get("inspected", ())), *_why(context, given))


REASON = {"reason": words("why, for the history")}
CAUSE, FIX = {"cause": words("ID of the cause or the proposal")}, {"fix": words("ID of the correction")}
READ = {"revision": {"type": "integer", "description": "revision of the correction that the page shows"}}
FINDINGS = {"findings": {"type": "array", "items": words("ID of a finding or a proposal"), "description": "findings"}}
NAMED = {"title": words("a short name for the cause"), "mechanism": words("how the findings came about"), "remedy": words("what settles all of them"),
         "owner": {"type": "string", "enum": list(r.OWNERS), "description": "who has to act"}}
WORDS = {"type": "array", "description": "own words of this person for single places",
         "items": {"type": "object", "properties": {"place": words("ID of the place"), "text": words("the new words with their markup")}, "required": ["place", "text"], "additionalProperties": False}}

ACTIONS = (
    Action("correct.list", "Causes, proposals for findings without one, and the correction of each cause", IDENT, _list, ("project",)),
    Action("correct.cause", "A cause with every finding and its history", {**IDENT, **CAUSE}, _cause, ("project", "cause")),
    Action("correct.fix", "A correction with every place, its verifications and its history", {**IDENT, **FIX}, _fix, ("project", "fix")),
    Action("correct.files", "The change as files for a person. Nothing is changed", {**IDENT, **FIX, **READ}, _files, ("project", "fix", "revision")),
    Action("correct.confirm", "Say that findings have one cause, or give a cause other words",
           {**IDENT, "ids": {"type": "array", "items": words("ID of a proposal, a finding or a cause"), "description": "what belongs together"}, **NAMED, **REASON}, _confirm, ("project", "ids", "reason"), long=True),
    Action("correct.join", "Add findings to a cause", {**IDENT, **CAUSE, **FINDINGS, **REASON}, _join, ("project", "cause", "findings", "reason"), long=True),
    Action("correct.merge", "Make one cause of several",
           {**IDENT, "causes": {"type": "array", "items": words("ID of a cause"), "description": "at least two causes"}, **NAMED, **REASON}, _merge, ("project", "causes", "reason"), long=True),
    Action("correct.split", "Make two causes of one", {**IDENT, **CAUSE, **FINDINGS, **NAMED, **REASON}, _split, ("project", "cause", "findings", "reason"), long=True),
    Action("correct.withdraw", "Say that findings have no common cause", {**IDENT, **CAUSE, **REASON}, _withdraw, ("project", "cause", "reason"), long=True),
    Action("correct.owner", "Decide who has to act, or say that it should be somebody else",
           {**IDENT, **CAUSE, "owner": {"type": "string", "enum": list(r.SIDES), "description": "who has to act"}, "dispute": {"type": "boolean", "description": "only object and let somebody else decide"}, **REASON},
           _owner, ("project", "cause", "owner", "dispute", "reason"), long=True),
    Action("correct.wait", "Let the findings of a cause wait until a day, or go on with them now", {**IDENT, **CAUSE, "until": words("day such as 2027-07-01"), **REASON}, _wait, ("project", "cause", "reason"), long=True),
    Action("correct.propose", "Prepare the correction of a cause and try it on a copy", {**IDENT, **CAUSE, "words": WORDS, "summary": words("what the correction does")}, _propose, ("project", "cause"), long=True),
    Action("correct.approve", "Agree with the words of somebody else", {**IDENT, **FIX, **READ, **REASON}, _approve, ("project", "fix", "revision", "reason"), long=True),
    Action("correct.reject", "Give a correction up", {**IDENT, **FIX, **READ, **REASON}, _reject, ("project", "fix", "revision", "reason"), long=True),
    Action("correct.applied", "Read the documents again after a person changed them", {**IDENT, "id": words("ID of the correction, or of a cause that was corrected without one"), "summary": words("what was changed")},
           _applied, ("project", "id"), long=True),
    Action("correct.verify", "Judge the new and the former state of every place again",
           {**IDENT, **FIX, "inspected": {"type": "array", "items": words("ID of a place that this person read"), "description": "places that no rule can judge"}, **REASON}, _verify, ("project", "fix", "reason"), long=True),
)
