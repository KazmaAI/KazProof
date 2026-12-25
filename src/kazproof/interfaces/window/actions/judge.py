"""Actions of the area `judge`: the AI as the judge. Each one runs `kazproof judge` or a decision of a person, and this module only puts the answers into the order of the page."""
from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path
import shutil
from typing import Any

from ....app import judge_seen, permitting, prompting
from ....app.outcome import Outcome
from ....assist import known
from ....domain.errors import InvalidInput, NotPermitted
from ....domain.wire import digest, plain, utc_text
from ....permissions import EFFORTS, Assistance, ending, load_permissions
from ....project import load_project
from ....storage import leftover
from ....storage.store import system_clock
from . import IDENT, PROJECT, Action, Context, name, option, words

PURPOSE = "judge"  # in the permission file
MANY = 500  # requests of one run at most. The limits of the permission count besides
REASONS = 10  # refused answers that the page explains
VERDICTS = ("supported", "contradicted", "insufficient", "conflict")  # what a person can say about a statement
AGREED = "I agree with the AI. "
LINES = """[[assistance]]
name = "judge"
kind = "messages"                       # or "chat", or "command" for a program on this computer
model = "NAME-OF-THE-MODEL"
address = "https://ADDRESS/v1/messages"
key = "NAME_OF_THE_VARIABLE"            # an environment variable that holds the key, never the key itself
sources = {sources}
purposes = ["judge"]
words = []                              # names and words that nobody outside may read
retention = "What the provider does with the texts"
until = "{until}"
calls = 200
input_tokens = 2000000
output_tokens = 400000
cost = "5.00"
currency = "USD"
price_input = "3"                       # for a million tokens
price_output = "15"
"""


# How far it is ------------------------------------------------------------------------------------------------------

def _status(context: Context, given: Mapping[str, Any]) -> Mapping[str, Any]:
    """What `judge status` and `judge answers` say, with the time of the last answer. The page asks this every few seconds."""
    told, seen = context.run("judge", "status", PROJECT).result, context.run("judge", "answers", PROJECT, "--limit", "0").result
    basis, left = told["evaluated"] is not None, told["waiting"]
    refused = [x["reason"] for x in told["refused"]]
    return {"on": told["on"], "checked": basis, "judged": told["judged"], "left": left["total"], "kinds": {k: n for k, n in left.items() if k != "total"}, "changed": seen["again"], "refused": {"count": len(refused), "reasons": list(dict.fromkeys(refused))[:REASONS]},
            "agents": seen["agents"], "last": seen["last"], "since": seen["checked"], "at": utc_text(system_clock()), "answers": seen["counts"], "outdated": seen["outdated"], "models": _models(context) if told["on"] and basis else []}


def _text(context: Context, given: Mapping[str, Any]) -> Outcome:
    return context.run("agent", "prompt", "work", "--task=judge", option("--in", given["language"]), PROJECT)


def _answers(context: Context, given: Mapping[str, Any]) -> Mapping[str, Any]:
    return context.run("judge", "answers", PROJECT, *(option(f"--{k}", given[k]) for k in ("which", "skip", "limit") if k in given)).result


# A model that KazProof asks itself ------------------------------------------------------------------------------------

def _terms(rule: Assistance) -> str:
    """Whoever agreed to these terms is asked again if one of them changes."""
    return digest([plain(getattr(rule, x)) if x not in ("until", "cost", "price_input", "price_output") else str(getattr(rule, x)) for x in ("name", "kind", "model", "sources", "until", "calls", "cost", "currency", "price_input", "price_output", "retention", "address", "command", "words", *(("program", "effort") if rule.kind == "program" else ()))])


def _rules(context: Context) -> list[Assistance]:
    """The models that this person permitted for judging. A file with a mistake allows nothing, and the settings say why."""
    place = context.home.permissions(context.config)
    if place is None:
        return []
    try:
        project = load_project(context.config)
        return [x for x in load_permissions(place, project.project, context.config.parent).assistance if PURPOSE in x.purposes]
    except (InvalidInput, NotPermitted):
        return []


def _ident(context: Context) -> str:
    return context.home.ident(str(context.config))


def _models(context: Context) -> list[dict[str, Any]]:
    rules = _rules(context)
    if not rules:
        return []
    used, agreed, now = context.run("assist", "usage", PROJECT).result, context.home.agreed(_ident(context)), system_clock()
    rows = []
    for x in rules:
        spent, said, terms = used["totals"].get(x.name, {}), agreed.get(x.name, {}), _terms(x)
        rows.append({"name": x.name, "model": x.model, "address": x.address, "sources": list(x.sources), "until": ending(x.until), "ended": now >= x.until, "cost": str(x.cost), "spent": spent.get("cost", "0"), "currency": x.currency, "calls": max(0, x.calls - spent.get("calls", 0)), "retention": x.retention, "terms": terms, **({"program": x.program, "title": known.BY_NAME[x.program].title, "receiver": known.BY_NAME[x.program].receiver(x.model), "effort": x.effort} if x.kind == "program" else {}),
                     "agreed": said.get("at", "") if said.get("terms") == terms else ""})
    return rows


def _offers(context: Context, given: Mapping[str, Any]) -> Mapping[str, Any]:
    project = load_project(context.config)
    lines = LINES.format(sources="[" + ", ".join(f'"{x.id}"' for x in project.sources) + "]", until=f"{system_clock().year + 1}-12-31")
    begun = context.home.permissions(context.config) is not None
    return {"models": _models(context), "place": str(context.home.permissions_place(context.config)), "lines": lines if begun else f'schema = 1\nproject = "{project.project}"\n\n{lines}'}


def _agreed(context: Context, given: Mapping[str, Any]) -> Mapping[str, Any]:
    """Only to the terms that the page showed."""
    rule = next((x for x in _rules(context) if x.name == given["model"]), None)
    if rule is None or _terms(rule) != given["terms"]:
        raise InvalidInput("the permission of this model changed since the page showed it. Open the page again")
    context.home.agree(_ident(context), rule.name, {"terms": given["terms"], "at": utc_text(system_clock())})
    return {}


def _run(context: Context, given: Mapping[str, Any]) -> Outcome:
    """Nothing is sent before this person agreed to exactly these terms. The page asks for that, and this makes sure of it."""
    rule = next((x for x in _models(context) if x["name"] == given["model"] and x["agreed"]), None)
    if rule is None:
        raise NotPermitted("nobody agreed yet that this model is asked. Read on the page of the AI judge what is sent, and agree there")
    return context.run("judge", "run", PROJECT, option("--provider", given["model"]), option("--limit", max(1, min(MANY, rule["calls"]))), option("--actor", context.actor))


def _preview(context: Context, given: Mapping[str, Any]) -> Mapping[str, Any]:
    return _shown(context, given["model"])


def _shown(context: Context, provider: str, *more: str) -> Mapping[str, Any]:
    told = context.run("judge", "run", PROJECT, option("--provider", provider), "--limit=1", "--dry-run", *more).result
    first = next((x for x in told["requests"] if not x["withheld"]), None)
    return {"text": f"{first['instructions']}\n\n{first['material']}" if first else ""}


# An AI program of this computer ---------------------------------------------------------------------------------------

def _programs(context: Context, given: Mapping[str, Any]) -> Mapping[str, Any]:
    """What was found here. The one that this person allowed before stands first, because the page chooses it in advance."""
    told, sources = context.run("judge", "programs").result, [x.id for x in load_project(context.config).sources]
    former = next((x for x in _models(context) if "program" in x), None)
    ready = {x["name"] for x in told["programs"] if x["state"] == "ready"}
    return {"programs": [{k: v for k, v in x.items() if k != "path"} for x in told["programs"]], "chosen": former["program"] if former and former["program"] in ready else told["chosen"], "former": former, "sources": sources, "requests": permitting.REQUESTS, "days": permitting.DAYS}


def _allowing(context: Context, given: Mapping[str, Any], place: Path) -> Outcome:
    return context.run("judge", "allow", PROJECT, option("--program", given["program"]), option("--model", given["model"]), option("--effort", given["effort"]), option("--requests", given["requests"]), option("--permissions", place), option("--actor", context.actor))


def _allow(context: Context, given: Mapping[str, Any]) -> Outcome:
    """This person ticked the box beside exactly these values, so they are also asked no second time."""
    done = _allowing(context, given, context.home.permissions_place(context.config))
    rule = next(x for x in _rules(context) if x.name == given["program"])
    context.home.agree(_ident(context), rule.name, {"terms": _terms(rule), "at": utc_text(system_clock())})
    return done


def _first(context: Context, given: Mapping[str, Any]) -> Mapping[str, Any]:
    """What this program would get first. The permission for that lies in a folder of its own and is gone afterwards, so nobody was allowed anything."""
    folder = leftover.folder("ask")
    try:
        place = folder / "permissions.toml"
        if (own := context.home.permissions(context.config)) is not None:
            shutil.copyfile(own, place)  # It can name words that nobody outside may read.
        _allowing(context, given, place)
        return _shown(context, given["program"], option("--permissions", place))
    finally:
        shutil.rmtree(folder, ignore_errors=True)


# A person decides -----------------------------------------------------------------------------------------------------

def _said(context: Context, given: Mapping[str, Any], how: str, reason: str) -> Outcome:
    """The command that a person uses in Review as well, by what the answer is about."""
    if not context.home.person:
        raise InvalidInput("say who you are first, the history keeps the name with every answer")
    ident = name(given["id"])
    common = [option("--reason", reason), option("--actor", context.actor), *(option("--seen", x) for x in given.get("seen", ()))]
    if how == "confirm":
        return context.run("review", "triage", PROJECT, ident, option("--status", "triaged"), *common)
    if how in ("accept", "dismiss"):
        return context.run("review", how, PROJECT, ident, *common)
    return context.run("review", "decide", PROJECT, ident, option("--verdict", how), *common)


def _agree(context: Context, given: Mapping[str, Any]) -> Outcome:
    return _said(context, given, given["how"], AGREED + given.get("reason", ""))


def _overrule(context: Context, given: Mapping[str, Any]) -> Outcome:
    if not given["reason"].strip():
        raise InvalidInput("say why, or nobody can follow the decision later")
    return _said(context, given, given["how"], given["reason"])


HOW = {"type": "string", "enum": ["confirm", "accept", "dismiss", *VERDICTS, "partial", "no_claim"], "description": "What this person says"}
ID = {**IDENT, "id": words("ID of the finding, the difference or the answer"), "how": HOW, "reason": words("Why, in the words of the person"), "seen": {"type": "array", "items": words("ID@REVISION"), "description": "What the page showed. If somebody changed it since, nothing is recorded"}}
MODEL = {"model": words("name of the model in the permission file")}
PROGRAM = {"program": {"type": "string", "enum": list(known.NAMES), "description": "name of the AI program"}, "model": words("its model"), "effort": {"type": "string", "enum": list(EFFORTS), "description": "how long the model thinks"}, "requests": {"type": "integer", "description": "most requests from now on"}}
ACTIONS: tuple[Action, ...] = (
    Action("judge.status", "Whether the AI judges here, how far it is, and which agents answered", IDENT, _status, ("project",)),
    Action("judge.text", "The text that a person gives to an agent. It is sent to nobody", {**IDENT, "language": {"type": "string", "enum": list(prompting.LANGUAGES), "description": "language of the text"}}, _text, ("project", "language")),
    Action("judge.answers", "The answers of one kind by their cause, the gravest first", {**IDENT, "which": {"type": "string", "enum": list(judge_seen.KINDS)}, "skip": {"type": "integer"}, "limit": {"type": "integer"}}, _answers, ("project", "which")),
    Action("judge.switch", "Switch the AI judge of this project on or off", {**IDENT, "on": {"type": "boolean"}}, lambda c, g: c.run("judge", "on" if g["on"] else "off", PROJECT, option("--actor", c.actor)), ("project", "on"), long=True),
    Action("judge.programs", "The AI programs of this computer that can judge, and what each one offers. Nothing is sent", IDENT, _programs, ("project",)),
    Action("judge.first", "What an AI program would get first, word for word. Nothing is sent and nothing is allowed", {**IDENT, **PROGRAM}, _first, ("project", *PROGRAM)),
    Action("judge.allow", "Let an AI program of this computer judge. This person read who gets the texts and ticked the box", {**IDENT, **PROGRAM}, _allow, ("project", *PROGRAM), long=True),
    Action("judge.forbid", "Take the permission of an AI program back", {**IDENT, "program": PROGRAM["program"]}, lambda c, g: c.run("judge", "forbid", PROJECT, option("--program", g["program"]), option("--permissions", c.home.permissions_place(c.config))), ("project", "program"), long=True),
    Action("judge.models", "The models that this person permitted, what they may see and what they may cost", IDENT, _offers, ("project",)),
    Action("judge.agreed", "Remember that this person agreed to ask a model on these terms", {**IDENT, **MODEL, "terms": words("digest of the terms that the page showed")}, _agreed, ("project", "model", "terms"), long=True),
    Action("judge.preview", "What would be sent first, word for word. Nothing is sent", {**IDENT, **MODEL}, _preview, ("project", "model")),
    Action("judge.run", "Ask a permitted model. This person has to have agreed before", {**IDENT, **MODEL}, _run, ("project", "model"), long=True),
    Action("judge.agree", "Confirm an answer of the AI in the name of this person", ID, _agree, ("project", "id", "how"), long=True),
    Action("judge.overrule", "Decide against the AI in the name of this person", ID, _overrule, ("project", "id", "how", "reason"), long=True),
)
