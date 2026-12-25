"""Ask a permitted model for verdicts. It gets the same packages as any other agent, its answers pass the same checks, and what it costs passes the same limits as every request to a model."""
from __future__ import annotations

from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import Any

from ..assist import tasks
from ..assist.contract import Question
from ..domain.errors import Cancelled, Conflict
from ..domain.wire import digest
from ..permissions import Assistance
from ..project import Project, load_project
from ..storage.store import Clock, Store, system_clock
from . import judge_answers, judge_queue, judge_texts
from .asking import ask, interrupted, prepare, provider_for, totals
from .assisting import TOLD, _told, allowed
from .auditing import assessor
from .following import last_evaluation
from .judging import OFF, recorded
from .outcome import Outcome, count
from .workspace import open_store

REQUESTS, AT_ONCE = 20, 5  # of one run, and items of one request
ALONE = """
You get nothing but this message, so you cannot open other files. Judge with the passages that you see, and quote only from them. If they do not decide an item, say insufficient, and if you cannot tell at all, say unclear. Leave "looked" empty, and give 0 as the line of a text without one.
"""
SIDE = ("text", "file", "line", "at", "language", "around", "under", "holds_for")
PASSAGE = ("id", "text", "file", "line", "at", "role", "decides", "why", "language", "around", "under")


def _text(told: str) -> dict[str, Any]:
    return {"type": "string", "description": told}


def _object(**members: Any) -> dict[str, Any]:
    return {"type": "object", "properties": members, "required": list(members), "additionalProperties": False}


def _list(items: Mapping[str, Any]) -> dict[str, Any]:
    return {"type": "array", "items": items}


SCHEMA = _object(answers=_list(_object(
    id=_text("The id of the item, such as Q1"), reason=_text("Why, in one or two plain sentences"), verdict={"type": "string", "enum": [*judge_answers.VERDICTS, tasks.UNCLEAR]},
    proof=_list(_object(file=_text("The file of the passage"), line={"type": "integer", "description": "Its line, or 0"}, quote=_text("Exact words of the passage or of the lines around it"))), change={"type": "string", "enum": list(judge_answers.CHANGES)},
    severity={"type": "string", "enum": [*judge_answers.r.SEVERITIES, "none"]}, cause=_text("Why it is wrong, in a few words, or nothing"), parts=_list(_object(subject=_text("Words of the sentence"), verdict={"type": "string", "enum": list(judge_answers.STATEMENT)}, reason=_text("Why"))))))


def question(items: Iterable[Mapping[str, Any]]) -> Question:
    """One package without anything that only a workspace understands. Items are named Q1, Q2 and so on in this order."""
    shown, names = [], []
    for n, item in enumerate(items, 1):
        side = lambda x: {k: x[k] for k in SIDE if x.get(k)}  # noqa: E731
        names.append(item["statement"]["occurrence"] or item["id"])
        shown.append({"id": f"Q{n}", "question": item["question"], "statement": side(item["statement"]), **({"other": side(item["other"])} if "other" in item else {}), "passages": [{k: p[k] for k in PASSAGE if p.get(k) or k == "decides"} for p in item["passages"]], "hint": item["hint"]})
    nothing = {"answers": [{"id": x["id"], "reason": "This provider knows nothing.", "verdict": tasks.UNCLEAR, "proof": [], "change": "none", "severity": "none", "cause": "", "parts": []} for x in shown]}
    return Question("judge", judge_texts.INSTRUCTIONS + ALONE, {"items": shown}, SCHEMA, nothing, tuple(names))


def _seen(item: dict[str, Any], rule: Assistance) -> dict[str, Any] | None:
    """The item as this model may see it, or nothing if its own sentence is not permitted. A text that speaks to a model is not sent at all."""
    sides = [item["statement"], *([item["other"]] if "other" in item else [])]
    if any(x["file"].partition("/")[0] not in rule.sources or "speaks_to_a_model" in x for x in sides) or item["kind"] == "open" and "pages" in item:
        return None  # Two whole pages cannot be judged from a package either.
    passages = [p for p in item["passages"] if p["source"] in rule.sources and "speaks_to_a_model" not in p]
    hidden = len(passages) < len(item["passages"])
    return {**item, "passages": passages, **({"hint": {**item["hint"], "why": ""}} if hidden else {})}  # The words of a rule can quote what may not be sent.


def _answers(data: Mapping[str, Any], items: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], list[str]]:
    """In the form of every other agent, and the items about which the model could not tell."""
    named, rows, unsure = {f"Q{n}": x for n, x in enumerate(items, 1)}, [], []
    for said in data["answers"]:
        item = named.pop(said["id"], None)
        if item is None:
            continue
        if said["verdict"] == tasks.UNCLEAR:
            unsure.append(item["id"])
            continue
        looked = list(dict.fromkeys(x["file"] for x in (*item["passages"], item["statement"]))) if said["verdict"] == "insufficient" else []
        rows.append({"id": item["id"], "revision": item["revision"], "verdict": said["verdict"], "reason": said["reason"], "proof": [{"file": p["file"], "quote": p["quote"], **({"line": p["line"]} if p["line"] > 0 else {})} for p in said["proof"]],
                     "change": said["change"], "severity": "" if said["severity"] == "none" else said["severity"], "cause": said["cause"][:300], "parts": said["parts"], "looked": looked})
    return rows, [*unsure, *(x["id"] for x in named.values())]


def _package(store: Store, project: Project, rule: Assistance, moment: str, kind: str | None, known: set[str]) -> tuple[list[dict[str, Any]], int]:
    """The next items that this model may see and was not asked about in this run, and how many had to be left out."""
    maker, left_out = judge_queue.Maker(store, project, assessor(store, project, moment)), 0
    while True:
        found = [w for w in judge_queue.queue(store) if w.id not in known]
        chosen, _ = judge_queue.package(store, found, kind, AT_ONCE)
        if not chosen:
            return [], left_out
        known.update(w.id for w in chosen)
        items = [x for w in chosen if (x := _seen(maker.make(w), rule)) is not None]
        left_out += len(chosen) - len(items)
        if items:
            return items, left_out


def run(config: Path, *, permissions: Path | None, provider: str | None = None, limit: int = REQUESTS, kind: str | None = None, dry_run: bool = False, state_dir: Path | None = None, actor: str = "operator", clock: Clock = system_clock) -> Outcome:
    """Each answer is kept at once, so whatever stops the run loses nothing."""
    project = load_project(config, state_dir=state_dir, permissions=permissions)
    if not project.judge:
        raise Conflict(OFF)
    rule = allowed(project, provider, "judge", clock)
    told: list[dict[str, Any]] = []
    unsure: list[str] = []
    known: set[str] = set()
    shown, stopped, asked, left_out = [], "", 0, 0
    with open_store(project, readonly=dry_run, clock=clock) as store:
        moment = last_evaluation(store)["moment"]
        before = {u.ref for u in store.heads("usage")}
        work = None
        for ordinal in range(1, limit + 1):
            items, closed = _package(store, project, rule, moment, kind, known)
            left_out += closed
            if not items:
                break
            request = question(items)
            if dry_run:
                prepared, redactor, withheld = prepare(rule, request)
                shown.append({"items": [x["id"] for x in items], "withheld": withheld, "instructions": prepared.instructions, "material": prepared.material, "redacted": dict(sorted(redactor.counts.items()))})
                continue
            if work is None:
                work = store.start_run("assist", digest(["judge", rule.name, store.last_event()[0]]), owner=actor)
                interrupted(store, actor=actor)
                client = provider_for(rule)
            answer = ask(store, work, rule, project.permissions.digest, client, request, ordinal=ordinal, actor=actor)
            if answer.status == "cancelled":
                work.finish("cancelled", {"asked": asked})
                raise Cancelled(f"stopped after {count(asked, 'request')}, the verdicts so far are kept")
            asked += answer.status != "limit"
            if answer.status == "answered":
                rows, silent = _answers(answer.data, items)
                unsure += silent
                told += judge_answers.keep(store, project, rows, f"{rule.name}: {rule.model}") if rows else []
            elif answer.status in TOLD:
                unsure += [x["id"] for x in items]
                stopped = TOLD[answer.status].format(answer.detail or "no reason was given")
            if answer.final:
                stopped = answer.detail
                break
        if work is not None:
            work.finish("completed", {"asked": asked, **({"stopped": stopped} if stopped else {})})
        used = totals([u for u in store.heads("usage") if u.ref not in before and u.provider == rule.name]).get(rule.name) if not dry_run else None
        left = judge_queue.counted(judge_queue.queue(store))
    about = [f"{count(left_out, 'question')} not shown to {rule.name}, because the permission does not name the source, or because a text speaks to a model. An agent or a person looks at them"] if left_out else []
    if dry_run:
        lines = [f"{count(len(shown), 'request')} would go to {rule.name} ({rule.model}). Nothing was sent", *about, *(["", "Instructions", *shown[0]["instructions"].splitlines()] if shown else [])]
        lines += [y for x in shown for y in ("", f"Not sent, it holds {x['withheld']}" if x["withheld"] else f"Request about {', '.join(x['items'])}", *([] if x["withheld"] else x["material"].splitlines()))]
        return Outcome("judge run", {"provider": rule.name, "model": rule.model, "dry_run": True, "requests": shown, "not_shown": left_out, "left": left}, lines)
    outcome = recorded("judge run", told, left, f"{rule.name}: {rule.model}", provider=rule.name, model=rule.model, simulated=rule.simulated, requests=asked, unclear=unsure, not_shown=left_out, stopped=stopped or None, usage=used)
    outcome.lines = [f"Asked {rule.name} ({rule.model}) with {count(asked, 'request')}" if asked else "Nothing was asked", *outcome.lines, *([f"{count(len(unsure), 'question')} without a usable answer"] if unsure else []), *about, *([f"Stopped: {stopped}"] if stopped else []), *([_told(rule.name, used)] if used else []),
                     *(["No model gave these answers"] if rule.simulated else [])]
    outcome.status = "incomplete" if stopped else outcome.status
    return outcome

