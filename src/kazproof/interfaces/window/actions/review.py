"""Actions of the area `review`: what waits for a person, one piece of it, and the answers. Each answer is the console command of the same name."""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import replace
import re
from typing import Any

from ....app import auditing
from ....app.earlier import ANSWERS
from ....app.outcome import Outcome
from ....app.present import BECAME
from ....app.searching import JUDGED, KINDS, STATES
from ....app.showing import SORTS, VERDICTS
from ....domain import records as r
from ....domain.errors import InvalidInput
from ....domain.records import OWNERS, SEVERITIES
from ....extract.languages import sought
from . import IDENT, PROJECT, Action, Context, name, option, words

ID = {**IDENT, "id": words("ID of the piece")}
SEEN = {"seen": {"type": "array", "items": words("ID@REVISION"), "description": "What the page showed. If somebody changed it since, nothing is recorded"}}
WHY = {**ID, **SEEN, "reason": words("Why, in the words of the person")}
MANY = {key: {"type": "array", "items": words(told), "description": told} for key, told in (
    ("kind", f"Kinds: {', '.join(KINDS)}, or how two documents differ"), ("state", f"States: {', '.join(STATES)} or all"), ("severity", "How grave"), ("owner", "Who has to act"), ("source", "Sources"), ("document", "Documents as SOURCE/PATH"), ("language", "Languages of the statements"), ("judged", f"Who judged: {', '.join(JUDGED)}"))}
_DAY = re.compile(r"\d{4}-\d\d-\d\d")


def _list(context: Context, given: Mapping[str, Any]) -> Outcome:
    chosen = [option(f"--{key}", value) for key in MANY for value in given.get(key, ())]
    more = [option(f"--{key}", given[key]) for key in ("text", "skip", "limit", "around") if key in given]
    return context.run("review", "search", PROJECT, *chosen, *more)


def _earlier(context: Context, given: Mapping[str, Any]) -> Outcome:
    return context.run("review", "earlier", PROJECT, *(option("--became", x) for x in given.get("became", ())), *(option("--answer", x) for x in given.get("answer", ())), *(option(f"--{key}", given[key]) for key in ("audit", "text", "skip", "limit") if key in given))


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


def _lacking(context: Context, given: Mapping[str, Any]) -> Outcome:
    return context.run("statements", PROJECT, option("--lacking", given["what"]), *(option(f"--{key}", value) for key, value in {"limit": PAGE, **given}.items() if key in ("find", "limit", "skip") and value not in (None, "")))


def _agree(context: Context, given: Mapping[str, Any]) -> Outcome:
    """One reason for the pairs that a page showed, each with both sentences in full. KazProof can be wrong about them, so nobody confirms what was not shown. Only pairs with exactly the same words can be confirmed all at once."""
    if not context.home.person:
        raise InvalidInput("say who you are first, the history keeps the name with every answer")
    named = [r.split_ref(x) for x in dict.fromkeys(given.get("pairs", ()))]
    if len(named) > AGREED:
        raise InvalidInput(f"confirm at most {AGREED} pairs at once, because somebody has to compare the sentences of each")
    waiting = {x["agrees_with"]["comparison"]: x["agrees_with"] for x in context.run("statements", PROJECT, option("--lacking", "agrees")).result["statements"] if not x["agrees_with"]["confirmed"]}
    if any(ident not in waiting for ident, _ in named):
        raise InvalidInput("one of these pairs does not wait for an answer any more. Look at the list again")
    chosen = [ident for ident, _ in named] if named else [k for k, x in waiting.items() if x["relation"] == "same"]
    if not chosen:
        raise InvalidInput("no pair with exactly the same words waits for a person" if waiting else "no agreement waits for a person")
    return context.run("review", "accept", PROJECT, *map(name, chosen), *(option("--seen", x) for x in given.get("pairs", ())), option("--reason", given["reason"]), option("--actor", context.actor))


def _files(context: Context, given: Mapping[str, Any]) -> Outcome:
    """Every file that was read, also those that are no document, because the evidence often stands in one of them."""
    return context.run("documents", PROJECT, *(option("--state", x) for x in ("read", "partly", "other")), *(option(f"--{key}", given[key]) for key in ("source", "find", "limit", "skip") if given.get(key) not in (None, "")))


def _parts(context: Context, given: Mapping[str, Any]) -> Outcome:
    """What was read from one file, in parts that somebody can name as evidence."""
    told = context.run("read", PROJECT, "--", name(given["source"]), given["path"])
    wanted, skip = sought(given.get("find", "")), max(0, given.get("skip", 0))
    parts = [x for x in told.result["parts"] if x["text"] and wanted in sought(f"{x.get('key', '')} {x['text']}")]
    shown = [{**x, "repeated": _repeated(x, told.result["parts"])} for x in parts[skip:skip + PAGE]]
    return replace(told, result={**told.result, "parts": shown, "total": len(parts)})


def _repeated(part: Mapping[str, Any], parts: list[dict[str, Any]]) -> bool:
    """Whether its words or its name alone do not say which place is meant."""
    if "symbol" in part:
        return sum(x.get("symbol") == part["symbol"] for x in parts) > 1
    return "key" not in part and sum(x["text"].count(part["text"]) for x in parts) > 1


def _link(context: Context, given: Mapping[str, Any]) -> Outcome:
    way, what = given.get("way", "file"), given.get("what", "")
    if way != "file" and not what.strip():
        raise InvalidInput("say what the evidence is, such as its text or its name")
    if way == "lines" and not _LINES.fullmatch(what):
        raise InvalidInput(f"{what} names no lines such as 12 or 12-14")
    if way != "option" and not given.get("path", ""):
        raise InvalidInput("choose the file that holds the evidence")
    said = [option("--source", given["source"]), *([option("--path", given["path"])] if way != "option" else []), *([option(f"--{way}", what)] if way != "file" else []), *(option(f"--{key}", given[key]) for key in ("limit", "question", "at") if key in given)]
    return _answer(context, given, "link", *said, *(["--context"] if given.get("context") else []))


def _unlink(context: Context, given: Mapping[str, Any]) -> Outcome:
    return _answer(context, given, "unlink", *(option(f"--{key}", given[key]) for key in ("selector", "question") if key in given))


NEEDS = ("project", "id", "reason")
PAGE = 50
AGREED = 25  # pairs of one answer, as many as a page shows
_LINES = re.compile(r"\d+(-\d+)?")
WAYS = ("key", "quote", "lines", "symbol", "run", "option", "file")  # how a piece of evidence is named, as with `review link`
QUESTION = {"type": "string", "enum": ["behavior", "obligation", "publication", "measurement"], "description": "Which question the evidence answers"}
PAGED = {"find": words("Words that have to occur"), "skip": {"type": "integer"}, "limit": {"type": "integer"}}
ACTIONS: tuple[Action, ...] = (
    Action("review.list", "Find review work by its kind, state, document, language or words", {**IDENT, **MANY, "text": words("Words that all have to occur"), "skip": {"type": "integer"}, "limit": {"type": "integer"}, "around": words("ID whose place in the list is asked for")}, _list, ("project",)),
    Action("review.earlier", "The findings of an earlier audit by their old numbers, with what became of the sentence of each", {**IDENT, "audit": words("Only this earlier audit"), "became": {"type": "array", "items": {"type": "string", "enum": list(BECAME)}}, "answer": {"type": "array", "items": {"type": "string", "enum": list(ANSWERS)}}, "text": words("Words that all have to occur, such as an old number"),
           "skip": {"type": "integer"}, "limit": {"type": "integer"}}, _earlier, ("project",)),
    Action("review.show", "One piece with both sides, the reason, the possible answers and its history", ID, _show, ("project", "id")),
    Action("review.decide", "Say what the evidence says about a statement", {**WHY, "verdict": {"type": "string", "enum": list(VERDICTS)}, "question": words("Which question is answered")}, _decide, (*NEEDS, "verdict"), long=True),
    Action("review.accept", "Two statements are about the same thing, and the governing one decides", WHY, lambda c, g: _answer(c, g, "accept"), NEEDS, long=True),
    Action("review.dismiss", "Set a difference aside until one of its statements changes", WHY, lambda c, g: _answer(c, g, "dismiss"), NEEDS, long=True),
    Action("review.classify", "Say what kind of statement it is", {**WHY, "as": {"type": "string", "enum": list(SORTS)}}, lambda c, g: _answer(c, g, "classify", option("--as", g["as"])), (*NEEDS, "as"), long=True),
    Action("review.triage", "Confirm a finding, postpone it, accept it for a time, or say who acts and how grave it is", {**WHY, "status": {"type": "string", "enum": ["open", "triaged", "deferred", "accepted"]}, "owner": {"type": "string", "enum": list(OWNERS)}, "severity": {"type": "string", "enum": list(SEVERITIES)},
           "impact": words("What the mistake does to readers"), "until": words("Day on which it opens again")}, _triage, NEEDS, long=True),
    Action("review.withdraw", "The finding was wrong, as another person said before", WHY, lambda c, g: _answer(c, g, "withdraw"), NEEDS, long=True),
    Action("review.remove", "A statement that is no longer found was removed on purpose", WHY, lambda c, g: _answer(c, g, "remove"), NEEDS, long=True),
    Action("review.lacking", "Statements that kept the last check incomplete: without evidence, with evidence that does not show enough, or in agreement with a document that decides and not confirmed", {**IDENT, **PAGED, "what": {"type": "string", "enum": list(auditing.LACKING)}}, _lacking, ("project", "what")),
    Action("review.agree", "Confirm the pairs that a page showed: a statement and a document that decides say the same. Without names, only those with exactly the same words", {**IDENT, "pairs": SEEN["seen"], "reason": WHY["reason"]}, _agree, ("project", "reason"), long=True),
    Action("review.files", "Files in which the evidence can stand, and the sources that hold them", {**IDENT, **PAGED, "source": words("Only this source")}, _files, ("project",)),
    Action("review.parts", "What was read from one file, part by part", {**IDENT, "source": words("Its source"), "path": words("Its path in the source"), "find": PAGED["find"], "skip": PAGED["skip"]}, _parts, ("project", "source", "path")),
    Action("review.link", "Say which evidence answers a question about a statement", {**WHY, "source": words("Source that holds the evidence"), "path": words("File in that source"), "way": {"type": "string", "enum": list(WAYS)}, "what": words("The key, the exact words, the lines or the name"),
           "at": words("Where the exact words stand, as `review.parts` names the place, if the file holds them more than once"), "limit": {"type": "string", "enum": ["maximum", "minimum"]}, "question": QUESTION, "context": {"type": "boolean", "description": "Show it to people, but do not decide with it"}}, _link, (*NEEDS, "source"), long=True),
    Action("review.unlink", "Say that evidence does not answer the question about a statement", {**WHY, "selector": words("Only this piece of evidence"), "question": QUESTION}, _unlink, NEEDS, long=True),
    Action("review.check", "Take the answers into account, without reading the documents again", IDENT, lambda c, g: c.run("watch", PROJECT, "--no-snapshot", option("--actor", c.actor)), ("project",), long=True),
)
