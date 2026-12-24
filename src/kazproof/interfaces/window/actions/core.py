"""Actions of the frame: what this program is, and how much waits in a project."""
from __future__ import annotations

from collections.abc import Mapping
import platform
import sys
from typing import Any

from .... import __version__
from ....report.arabic import sentence
from ..home import FILE
from . import IDENT, PROJECT, Action, Context, words


def _about(context: Context, given: Mapping[str, Any]) -> Mapping[str, Any]:
    home = context.home
    return {"version": __version__, "python": platform.python_version(), "program": sys.executable or "", "system": f"{platform.system()} {platform.release()}".strip(), "settings": str(home.place / FILE), "problem": home.problem}


def _waiting(context: Context, given: Mapping[str, Any]) -> Mapping[str, Any]:
    """The number that the page with the list tells, without reading its pieces."""
    return {"waiting": context.run("review", "search", PROJECT, "--limit", "0").result["waiting"]}


def _arabic(context: Context, given: Mapping[str, Any]) -> Mapping[str, Any]:
    return {"found": {x: said for x in given["texts"] if (said := sentence(x, True)) is not None}}


ACTIONS = (
    Action("core.arabic", "Fixed sentences and values of the program in Arabic, as far as they have words", {"texts": {"type": "array", "items": words("a sentence or a value in English"), "description": "what the page shows"}}, _arabic, ("texts",)),
    Action("core.about", "Version, place of the settings and what was wrong with them", {}, _about),
    Action("core.waiting", "How many pieces of work wait for a person in this project", {**IDENT}, _waiting, ("project",)),
)
