"""Actions of the area `setup`: projects, this person and what KazProof needs."""
from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path
from typing import Any

from ....domain.errors import InvalidInput
from . import Action, Context, words


def _projects(context: Context, given: Mapping[str, Any]) -> Mapping[str, Any]:
    return {"projects": context.home.projects(), "person": context.home.person, "language": context.home.language, "look": context.home.look}


def _open(context: Context, given: Mapping[str, Any]) -> Mapping[str, Any]:
    path = Path(given["path"])
    if not path.is_absolute():
        raise InvalidInput("choose the project file with its whole path")
    return context.home.remember(path)


def _forget(context: Context, given: Mapping[str, Any]) -> Mapping[str, Any]:
    context.home.forget(given["project"])
    return {}


def _settings(context: Context, given: Mapping[str, Any]) -> Mapping[str, Any]:
    context.home.set(**given)
    return {"person": context.home.person, "language": context.home.language, "look": context.home.look}


ACTIONS = (
    Action("projects.list", "Projects that were opened before, and the settings of this person", {}, _projects),
    Action("projects.open", "Remember a project file and return its ID", {"path": words("whole path of the project file")}, _open, ("path",)),
    Action("projects.forget", "Leave a project out of the list. Nothing of it is deleted", {"project": words("ID of the project")}, _forget, ("project",)),
    Action("person.set", "Name, language and look of this person",
           {"person": words("name for the history"), "language": {"type": "string", "enum": ["en", "ar"]}, "look": {"type": "string", "enum": ["system", "dark", "light"]}}, _settings),
)
