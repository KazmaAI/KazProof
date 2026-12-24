"""Actions of the frame: what this program is, and how much waits in a project."""
from __future__ import annotations

from collections.abc import Mapping
import platform
import sys
from typing import Any

from .... import __version__
from ..home import FILE
from . import IDENT, PROJECT, Action, Context


def _about(context: Context, given: Mapping[str, Any]) -> Mapping[str, Any]:
    home = context.home
    return {"version": __version__, "python": platform.python_version(), "program": sys.executable or "", "system": f"{platform.system()} {platform.release()}".strip(), "settings": str(home.place / FILE), "problem": home.problem}


def _waiting(context: Context, given: Mapping[str, Any]) -> Mapping[str, Any]:
    """The same number that `kazproof inbox` tells."""
    return {"waiting": context.run("inbox", PROJECT).result["waiting"]}


ACTIONS = (
    Action("core.about", "Version, place of the settings and what was wrong with them", {}, _about),
    Action("core.waiting", "How many pieces of work wait for a person in this project", {**IDENT}, _waiting, ("project",)),
)
