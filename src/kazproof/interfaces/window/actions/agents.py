"""Actions for the prompts that a person gives to an agent. The window only shows them: it sends them to nobody and starts no agent. It can also teach the agents of this account to use KazProof."""
from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path
from typing import Any

from ....app import prompting, starting
from ....app.outcome import Outcome
from ....domain.errors import IntegrityError, InvalidInput
from . import IDENT, PROJECT, Action, Context, name, option, words

LANGUAGE = {"language": {"type": "string", "enum": list(prompting.LANGUAGES), "description": "language of the prompt"}}


def _paths(told: str) -> dict[str, Any]:
    return {"type": "array", "description": told, "items": words("whole path")}


def _whole(path: str) -> str:
    if not Path(path).is_absolute():
        raise InvalidInput("choose a folder or file with its whole path")
    return path


def _install(context: Context, given: Mapping[str, Any]) -> Outcome | Mapping[str, Any]:
    """A damaged package is no wrong choice, so the page needs another sentence for it."""
    folder = [name(_whole(given["folder"]))] if given.get("folder") else []
    try:
        return context.run("agent", "prompt", "install", *folder, option("--in", given["language"]))
    except IntegrityError as error:
        return {"problem": "damaged", "detail": str(error)}


def _work(context: Context, given: Mapping[str, Any]) -> Outcome:
    asked = ["agent", "prompt", "work", option("--task", given["task"]), option("--in", given["language"])]
    if given.get("earlier"):
        asked.append(option("--earlier", _whole(given["earlier"])))
    if given.get("project"):
        return context.run(*asked, PROJECT)
    for flag, part in (("--documents", "documents"), ("--decided-by", "deciding")):
        asked += [option(flag, _whole(x)) for x in given.get(part, ())]
    asked += [option("--language", x) for x in given.get("languages", ())]
    if given.get("place"):
        called = given.get("name", "").strip()
        if called in ("", ".", "..") or Path(called).name != called:
            raise InvalidInput("this cannot be the name of a folder")
        place = Path(_whole(given["place"])) / called
        asked += [option("--place", place), option("--permissions", context.home.permissions_place(place / starting.FILE))]
    return context.run(*asked)


ACTIONS = (
    Action("agents.skill", "Whether the agents of this account know KazProof", {}, lambda c, g: c.run("agent", "skill", "--state")),
    Action("agents.teach", "Write the instructions for agents into the two folders in which they look for skills. No agent is started", {}, lambda c, g: c.run("agent", "skill"), long=True),
    Action("agents.install", "The prompt with which an agent installs KazProof. Nothing is sent or started", {**LANGUAGE, "folder": words("whole path of the folder with the files of a release, or nothing for marked places")}, _install, ("language",)),
    Action("agents.work", "The prompt with which an agent checks documents. Nothing is sent or started",
           {**IDENT, **LANGUAGE, "task": {"type": "string", "enum": list(prompting.TASKS), "description": "what the agent does"}, "documents": _paths("folders with documents to check"), "deciding": _paths("folders with documents that decide"),
            "languages": {"type": "array", "description": "languages of the documents, the main one first", "items": words("tag such as en")}, "place": words("whole path of the folder in which the new one is made"),
            "name": words("name of the new folder"), "earlier": words("whole path of the earlier audit")}, _work, ("language", "task")),
)
