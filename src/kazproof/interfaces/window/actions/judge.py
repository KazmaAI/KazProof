"""Actions of the area `judge`: the AI as the judge. Each one runs `kazproof judge`, and this module only puts its answers into the order of the page."""
from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from . import IDENT, PROJECT, Action, Context, option, words

LANGUAGE = {"language": {"type": "string", "enum": ["en", "ar"], "description": "language of the text"}}
WHICH = {"wrong": ("contradicted", "partial", "conflict", "different"), "true": ("supported", "same"), "unrelated": ("unrelated",), "noclaim": ("no_claim",), "nothing": ("insufficient",)}
KINDS = (*WHICH, "disagree", "overruled")
MODEL = {"model": words("name of the model in the permission file")}


def _status(context: Context, given: Mapping[str, Any]) -> Mapping[str, Any]:
    return context.run("judge", "status", PROJECT).result


ACTIONS: tuple[Action, ...] = (
    Action("judge.status", "Whether the AI judges here, how far it is, and which agents answered", IDENT, _status, ("project",)),
    Action("judge.text", "The text that a person gives to an agent", {**IDENT, **LANGUAGE}, _status, ("project", "language")),
    Action("judge.answers", "The answers of one kind, by their cause", {**IDENT, "which": {"type": "string", "enum": list(KINDS)}, "skip": {"type": "integer"}, "limit": {"type": "integer"}}, _status, ("project", "which")),
    Action("judge.switch", "Switch the AI judge of this project on or off", {**IDENT, "on": {"type": "boolean"}}, lambda c, g: c.run("judge", "on" if g["on"] else "off", PROJECT), ("project", "on"), long=True),
    Action("judge.models", "The models that this person permitted, and what they may cost", IDENT, _status, ("project",)),
    Action("judge.agreed", "Remember that this person read the terms of a model", {**IDENT, **MODEL, "terms": words("digest of what the page showed")}, _status, ("project", "model", "terms")),
    Action("judge.preview", "The first request as it would be sent. Nothing is sent", {**IDENT, **MODEL}, _status, ("project", "model")),
    Action("judge.run", "Ask a permitted model", {**IDENT, **MODEL}, _status, ("project", "model"), long=True),
    Action("judge.agree", "Confirm an answer of the AI in the name of a person", {**IDENT, "id": words("ID of the answer"), "seen": {"type": "array", "items": words("ID@REVISION")}}, _status, ("project", "id"), long=True),
    Action("judge.overrule", "Decide against the AI in the name of a person", {**IDENT, "id": words("ID of the answer"), "seen": {"type": "array", "items": words("ID@REVISION")}, "verdict": words("what is right"), "reason": words("why")}, _status, ("project", "id", "verdict", "reason"), long=True),
)
