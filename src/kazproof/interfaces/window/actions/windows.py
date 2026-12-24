"""Actions for KazProof as a program of this computer: what starts it, and how it came here."""
from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from ....app.outcome import Outcome
from ....domain.errors import InvalidInput
from ..setup import Refused
from . import Action, Context, words

WHAT = {"what": {"type": "string", "enum": ["start-menu", "desktop", "command"], "description": "what to change"}, "language": words("language of the person, for the reason of a refusal")}


def _show(context: Context, given: Mapping[str, Any]) -> Outcome:
    return context.run("setup", "show")


def _change(word: str, context: Context, given: Mapping[str, Any]) -> Outcome:
    try:
        return context.run("setup", word, given["what"])
    except InvalidInput as problem:
        if isinstance(cause := problem.__cause__, Refused):  # The console says it in English. This person reads the page in their own language.
            raise InvalidInput(" ".join(filter(None, (cause.told("ar" if given.get("language") == "ar" else "en"), cause.detail)))) from problem
        raise


ACTIONS = (
    Action("windows.show", "How KazProof was installed here and what starts it", {}, _show),
    Action("windows.add", "Put KazProof into the Start menu or on the desktop, or make the command work", WHAT, lambda c, g: _change("add", c, g), ("what",), long=True),
    Action("windows.remove", "Take one of these away again", WHAT, lambda c, g: _change("remove", c, g), ("what",), long=True),
)
