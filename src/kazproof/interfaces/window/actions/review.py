"""Actions of the area `review`: what waits for a person, one piece of it, and the answers. Each answer is the console command of the same name."""
from __future__ import annotations

from collections.abc import Mapping
import re
from typing import Any

from ....app.outcome import Outcome
from ....app.searching import KINDS, STATES
from ....app.showing import SORTS, VERDICTS
from ....domain.errors import InvalidInput
from ....domain.records import OWNERS, SEVERITIES
from . import IDENT, PROJECT, Action, Context, name, option, words

ID = {**IDENT, "id": words("ID of the piece")}
SEEN = {"seen": {"type": "array", "items": words("ID@REVISION"), "description": "What the page showed. If somebody changed it since, nothing is recorded"}}
WHY = {**ID, **SEEN, "reason": words("Why, in the words of the person")}
MANY = {key: {"type": "array", "items": words(told), "description": told} for key, told in (
    ("kind", f"Kinds: {', '.join(KINDS)}, or how two documents differ"), ("state", f"States: {', '.join(STATES)} or all"), ("severity", "How grave"), ("owner", "Who has to act"), ("source", "Sources"), ("document", "Documents as SOURCE/PATH"), ("language", "Languages of the statements"))}
_DAY = re.compile(r"\d{4}-\d\d-\d\d")


def _list(context: Context, given: Mapping[str, Any]) -> Outcome:
    chosen = [option(f"--{key}", value) for key in MANY for value in given.get(key, ())]
    more = [option(f"--{key}", given[key]) for key in ("text", "skip", "limit", "around") if key in given]
    return context.run("review", "search", PROJECT, *chosen, *more)


def _show(context: Context, given: Mapping[str, Any]) -> Outcome:
    return context.run("review", "show", PROJECT, name(given["id"]), option("--actor", context.actor))


def _answer(context: Context, given: Mapping[str, Any], *command: str) -> Outcome:
    """Whoever answers has a name, because the history tells who it was."""
    if not context.home.person:
        raise InvalidInput("say who you are first, the history keeps the name with every answer")
    return context.run("review", command[0], PROJECT, name(given["id"]), *command[1:], *(option("--seen", x) for x in given.get("seen", ())), option("--reason", given["reason"]), option("--actor", context.actor))


def _decide(context: Context, given: Mapping[str, Any]) -> Outcome:
    return _answer(context, given, "decide", option("--verdict", given["verdict"]), *([option("--question", given["question"])] if "question" in given else []))


def _until(day: str) -> str:
    """A day as a person chooses it. The exception ends when it begins."""
    if not _DAY.fullmatch(day):
        raise InvalidInput(f"{day} is no day such as 2027-07-01")
    return f"{day}T00:00:00Z"


def _triage(context: Context, given: Mapping[str, Any]) -> Outcome:
    said = [option(f"--{key}", given[key]) for key in ("status", "severity", "owner", "impact") if key in given]
    return _answer(context, given, "triage", *said, *([option("--until", _until(given["until"]))] if "until" in given else []))


NEEDS = ("project", "id", "reason")
ACTIONS: tuple[Action, ...] = (
    Action("review.list", "Find review work by its kind, state, document, language or words", {**IDENT, **MANY, "text": words("Words that all have to occur"), "skip": {"type": "integer"}, "limit": {"type": "integer"}, "around": words("ID whose place in the list is asked for")}, _list, ("project",)),
    Action("review.show", "One piece with both sides, the reason, the possible answers and its history", ID, _show, ("project", "id")),
    Action("review.decide", "Say what the evidence says about a statement", {**WHY, "verdict": {"type": "string", "enum": list(VERDICTS)}, "question": words("Which question is answered")}, _decide, (*NEEDS, "verdict"), long=True),
    Action("review.accept", "Two statements are about the same thing, and the governing one decides", WHY, lambda c, g: _answer(c, g, "accept"), NEEDS, long=True),
    Action("review.dismiss", "Set a difference aside until one of its statements changes", WHY, lambda c, g: _answer(c, g, "dismiss"), NEEDS, long=True),
    Action("review.classify", "Say what kind of statement it is", {**WHY, "as": {"type": "string", "enum": list(SORTS)}}, lambda c, g: _answer(c, g, "classify", option("--as", g["as"])), (*NEEDS, "as"), long=True),
    Action("review.triage", "Confirm a finding, postpone it, accept it for a time, or say who acts and how grave it is", {**WHY, "status": {"type": "string", "enum": ["open", "triaged", "deferred", "accepted"]}, "owner": {"type": "string", "enum": list(OWNERS)}, "severity": {"type": "string", "enum": list(SEVERITIES)},
           "impact": words("What the mistake does to readers"), "until": words("Day on which it opens again")}, _triage, NEEDS, long=True),
    Action("review.withdraw", "The finding was wrong, as another person said before", WHY, lambda c, g: _answer(c, g, "withdraw"), NEEDS, long=True),
    Action("review.remove", "A statement that is no longer found was removed on purpose", WHY, lambda c, g: _answer(c, g, "remove"), NEEDS, long=True),
    Action("review.check", "Take the answers into account, without reading the documents again", IDENT, lambda c, g: c.run("watch", PROJECT, "--no-snapshot", option("--actor", c.actor)), ("project",), long=True),
)
