"""Actions of the area `results`: the overview, the checks, and what was read."""
from __future__ import annotations

from collections import Counter
from collections.abc import Callable, Mapping
from dataclasses import replace
from typing import Any

from ....app import comparing, listing
from ....app.outcome import Outcome
from ....domain.errors import InvalidInput
from ....project import doctor
from . import IDENT, PROJECT, Action, Context, name, option, words

PARTS = 100  # of one document on a page
BRIEF = 20  # examples that a page shows of one check
NOW = {"now": {"type": "boolean", "description": "also look at the files as they are now"}}
TODAY = {"today": {"type": "boolean", "description": "judge for this moment instead of the date in the project"}}
FIND = {"find": words("words that have to occur"), "source": words("only this source")}
PAGED = {"limit": {"type": "integer", "description": f"1 to {listing.MOST}"}, "skip": {"type": "integer", "description": "rows before this page"}}


def _given(given: Mapping[str, Any], *names: str) -> list[str]:
    """Each value as an option of the console with the same name."""
    if not 1 <= given.get("limit", 1) <= listing.MOST or given.get("skip", 0) < 0:
        raise InvalidInput(f"a page has 1 to {listing.MOST} rows")
    return [option(f"--{k}", given[k]) for k in names if given.get(k) not in (None, "")]


def _status(context: Context, given: Mapping[str, Any]) -> Outcome:
    return context.run("status", PROJECT, *(["--now"] if given.get("now") else []))


def _documents(context: Context, given: Mapping[str, Any]) -> Outcome:
    return context.run("documents", PROJECT, *_given(given, "source", "path", "find", "limit", "skip"), *(option("--state", x) for x in given.get("states", ())), *(["--now"] if given.get("now") else []))


def _statements(context: Context, given: Mapping[str, Any]) -> Outcome:
    return context.run("statements", PROJECT, *_given({"limit": listing.PAGE, **given}, "source", "path", "disposition", "find", "limit", "skip"))


def _read(context: Context, given: Mapping[str, Any]) -> Outcome:
    """One page of the parts. The console gives all of them with `--json`."""
    page = {"skip": 0, "limit": PARTS, **given}
    told = context.run("read", PROJECT, *_given(page, "limit", "skip"), "--", name(given["source"]), given["path"])
    parts = told.result["parts"]
    return replace(told, result={**told.result, "parts": parts[page["skip"]:page["skip"] + page["limit"]], "total": len(parts)})


def _moment(context: Context, given: Mapping[str, Any]) -> list[str]:
    return [option("--actor", context.actor), *(["--as-of=now"] if given.get("today") else [])]


def _check(context: Context, given: Mapping[str, Any]) -> Outcome:
    """Everything that a check needs: a place for its results, one comparison of the documents, and the audit, which follows both from then on. A source that came later is new to the audit, so the documents are compared once more."""
    how, known = _moment(context, given), context.run("status", PROJECT).result
    if not known["workspace"]:
        context.run("init", PROJECT, how[0])
    first = "compare" in known["checks"] and (not known["compared"] or bool(known["never_read"]) or any(x["captured"] is None for x in known["sources"]))
    if first:
        context.run("compare", PROJECT, *how)
    return context.run("audit", PROJECT, *how, *(["--no-snapshot"] if first else []))


def _continue(context: Context, given: Mapping[str, Any]) -> Outcome:
    """Go on with the documents and the day of the check that was stopped. A comparison alone is no check, so the audit follows it."""
    actor = option("--actor", context.actor)
    told = context.run("resume", PROJECT, actor)
    if told.command == "compare":
        return context.run("audit", PROJECT, actor, "--no-snapshot", option("--as-of", told.result["moment"]))
    return _check(context, given) if told.command == "resume" else told


def _numbers(found: Mapping[str, int]) -> dict[str, int]:
    return {k: n for k, n in found.items() if n}


def _compared(told: Outcome) -> dict[str, Any]:
    totals: Counter[str] = Counter()
    for found in told.result["totals"].values():
        totals.update(found)
    return {"numbers": _numbers({**{k: totals[k] for k in comparing.WORK}, "agrees": totals["agrees"] + totals["same"], "unmatched": totals["unmatched"], "uncovered": totals["uncovered"], "repeated": len(told.result["duplicates"])})}


def _changed(told: Outcome) -> dict[str, Any]:
    """What an answer was and is. A longer list is cut, and `more` tells how much is left."""
    found = told.result
    answers = [{"text": x["text"], "language": x["language"], "source": x["source"], "path": x["place"], "before": x["before"], "after": x["after"]} for x in found["direct"]]
    points = [{"id": x["comparison"], "relation": x["relation"], "status": x["status"]} for x in found["comparisons"]]
    more = found.get("more", {})
    return {"numbers": _numbers({k: len(found[k]) + more.get(k, 0) for k in ("changes", "direct", "comparisons", "ended")}), "answers": answers[:BRIEF], "points": points[:BRIEF]}


def _brief(command: str, shape: Callable[[Outcome], dict[str, Any]], *more: str, history: bool = True) -> Callable[[Context, Mapping[str, Any]], Mapping[str, Any]]:
    """Only what the page shows. The whole result can hold thousands of rows, and it is stored for the lists."""
    def call(context: Context, given: Mapping[str, Any]) -> Mapping[str, Any]:
        told = context.run(command, PROJECT, *more, *(_moment(context, given) if history else ["--as-of=now"] if given.get("today") else []))
        return {"command": command, "completeness": told.completeness, "open": told.status == "findings", "gaps": len(told.diagnostics), **shape(told)}
    return call


def _totals(told: Outcome) -> dict[str, Any]:
    return {"numbers": _numbers(told.result["totals"])}


def _doctor(context: Context, given: Mapping[str, Any]) -> Mapping[str, Any]:
    return doctor(context.config)


NEEDS = ("project",)
ACTIONS = (
    Action("results.status", "The last check, what waits, what is new and what was not read", {**IDENT, **NOW}, _status, NEEDS),
    Action("results.documents", "One page of the documents with their states", {**IDENT, **NOW, **FIND, **PAGED, "path": words("only this document"),
           "states": {"type": "array", "items": {"type": "string", "enum": [*listing.STATES, listing.CHANGED, listing.OPEN]}}}, _documents, NEEDS),
    Action("results.statements", "One page of the statements that were read", {**IDENT, **FIND, **PAGED, "path": words("only this document"),
           "disposition": {"type": "string", "enum": ["checkable", "procedure", "narrative", "example", "unclassified"]}}, _statements, NEEDS),
    Action("results.read", "One page of what was read from a document, with the place of each part", {**IDENT, **PAGED, "source": words("its source"), "path": words("its path in the source")}, _read, (*NEEDS, "source", "path")),
    Action("results.check", "Read the documents and check them", {**IDENT, **TODAY}, _check, NEEDS, long=True),
    Action("results.continue", "Go on with a check that was stopped", IDENT, _continue, NEEDS, long=True),
    Action("results.watch", "Check again only what changed", {**IDENT, **TODAY}, _brief("watch", _changed), NEEDS, long=True),
    Action("results.impact", "What a check would change now. Nothing is kept", {**IDENT, **TODAY}, _brief("impact", _changed, "--keep-nothing", option("--limit", BRIEF), history=False), NEEDS, long=True),
    Action("results.compare", "Compare the documents with those that decide, and with each other", {**IDENT, **TODAY}, _brief("compare", _compared), NEEDS, long=True),
    Action("results.translations", "Compare documents with their translations", IDENT, _brief("translations", _totals), NEEDS, long=True),
    Action("results.site", "Compare documents with the published site", IDENT, _brief("site", _totals), NEEDS, long=True),
    Action("results.inventory", "Names of the product that no document explains", IDENT, _brief("inventory", _totals), NEEDS, long=True),
    Action("results.doctor", "Read the project file and tell what it names", IDENT, _doctor, NEEDS),
)
