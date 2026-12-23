"""Ask a permitted model about statements that wait for a person. Its answers are suggestions beside the queue and change nothing in it."""
from __future__ import annotations

from collections.abc import Iterable
from dataclasses import replace
from pathlib import Path
from typing import Any

from ..assist import checks, tasks
from ..assist.budget import reserve, shortage, spent, written
from ..domain import records as r
from ..domain.errors import Cancelled, Conflict, NotPermitted
from ..domain.wire import digest, loads, utc_text
from ..evidence.assess import Assessor
from ..permissions import Assistance, ending
from ..project import Project, load_project
from ..storage.store import Change, Clock, Store, system_clock
from . import suggesting
from .asking import Asked, ask, interrupted, prepare, provider_for, readable, totals
from .auditing import assessor, evaluated, inputs, moment_of
from .outcome import Outcome, count
from .reviewing import places
from .suggesting import Item, Task, proposal_id, to_classify, to_judge, together
from .tracing import title
from .workspace import open_store

SHOWN = 20
AGAIN = ("busy", "timeout", "failed", "cancelled")  # said nothing about the statement, so the next run asks once more
TOLD = {"withheld": "Not sent, because it holds {0}.", "refused": "The model refused: {0}.", "invalid": "The answer cannot be used: {0}.", "busy": "No answer: {0}.", "timeout": "No answer: {0}.",
        "failed": "No answer: {0}.", "cancelled": "No answer: {0}."}


def allowed(project: Project, name: str | None, purpose: str | None, clock: Clock) -> Assistance:
    if project.permissions is None:
        raise NotPermitted("no model is asked without a permission. Name a permission file with --permissions, it lies outside of the project")
    return project.permissions.to_assist(name, purpose, clock())


def _todo(store: Store, project: Project, rule: Assistance, purpose: str, moment: str, idents: list[str], again: bool) -> tuple[list[Task], dict[str, Any]]:
    """What would be asked, and why the rest is not."""
    only = [i for ident in idents for i in places(store, ident)[0]] if idents else None
    without = 0
    if purpose == "judge":
        if evaluated(store) != inputs(store, project, moment):
            raise Conflict("sources, statements or rules changed since the last evaluation, run kazproof watch first")
        items, without = to_judge(store, assessor(store, project, moment), only)
    else:
        items = to_classify(store, only)
    closed = [x for x in items if not x.sources <= set(rule.sources)]
    ready = [x for x in items if x.sources <= set(rule.sources)]
    known = [] if again else [x for x in ready if _answered(store, x, purpose, rule)]
    left = {x.occurrence.id + (x.question or "") for x in known}
    skipped = {"without_evidence": without, "not_permitted": len(closed), "sources": sorted({s for x in closed for s in x.sources - set(rule.sources)}), "asked_before": len(known)}
    return together(purpose, [x for x in ready if x.occurrence.id + (x.question or "") not in left]), skipped


def _answered(store: Store, item: Item, purpose: str, rule: Assistance) -> bool:
    """Whether this model was already asked exactly this."""
    found = store.find(proposal_id(item, purpose, rule.name))
    if found is None or found.status == "outdated" or (found.key, found.model) != (item.key, rule.model):
        return False
    return found.usage is None or store.get(found.usage).status not in AGAIN


def _skipped(found: dict[str, Any]) -> list[str]:
    lines = []
    if found["not_permitted"]:
        lines.append(f"{count(found['not_permitted'], 'statement')} not shown, because the permission does not name {', '.join(found['sources'])}")
    if found["without_evidence"]:
        lines.append(f"{count(found['without_evidence'], 'statement')} without evidence that can be read. Use kazproof review link")
    if found["asked_before"]:
        lines.append(f"{count(found['asked_before'], 'statement')} asked before with the same words. Use --again to repeat that")
    return lines


def show(config: Path, *, purpose: str, permissions: Path | None, provider: str | None = None, idents: list[str] = (), again: bool = False, limit: int = SHOWN, as_of: str | None = None,
         state_dir: Path | None = None, clock: Clock = system_clock) -> Outcome:
    """Exactly what `run` would send. Nothing is sent and nothing is written."""
    project = load_project(config, state_dir=state_dir, permissions=permissions)
    rule = allowed(project, provider, purpose, clock)
    with open_store(project, clock=clock) as store:
        todo, skipped = _todo(store, project, rule, purpose, moment_of(project, as_of, clock), list(idents), again)
        used, rows = spent(rule.name, store.heads("usage")), []
        most, stops = used, ""
        for task in todo[:limit]:
            request, redactor, withheld = prepare(rule, task.ask)
            need = reserve(rule, request)
            if not withheld:
                stops = stops or shortage(rule, most, need)
                most = most.plus(need) if not stops else most
            rows.append({"statements": [x.occurrence.id for x in task.all], "withheld": withheld, "instructions": request.instructions, "material": loads(request.material), "redacted": dict(sorted(redactor.counts.items())),
                         "most": {"input_tokens": need.input_tokens, "output_tokens": need.output_tokens, "cost": written(need.cost)}})
    sent = [x for x in rows if not x["withheld"]]
    lines = [f"{count(len(sent), 'request')} would go to {rule.name} ({rule.model}). Nothing was sent.", f"At most {written(most.cost - used.cost)} {rule.currency}".rstrip() + f" after {written(used.cost)} of {written(rule.cost)}" if rule.kind != "stub" else "It runs here and costs nothing.",
             *([f"It would stop early: {stops}"] if stops else []), *_skipped(skipped)]
    if len(todo) > limit:
        lines.append(f"{len(todo) - limit} more requests, use --limit to change how many are asked at once")
    if sent:
        lines += ["", "Instructions", *sent[0]["instructions"].splitlines()]
    for row in rows:
        lines += ["", f"Not sent, it holds {row['withheld']}: {', '.join(row['statements'])}" if row["withheld"] else f"Request about {', '.join(row['statements'][:SHOWN])}", *(readable(row["material"]).splitlines() if not row["withheld"] else [])]
    return Outcome("assist show", {"provider": rule.name, "model": rule.model, "purpose": purpose, "requests": rows, "more": max(0, len(todo) - limit), "skipped": skipped, "stops": stops}, lines)


def _unresolved(asked: Asked) -> str:
    return TOLD[asked.status].format(asked.detail or "no reason was given")


def _write(store: Store, change: Change, item: Item, purpose: str, run: str, rule: Assistance, asked: Asked, now: str, **values: Any) -> r.Proposal:
    ident = proposal_id(item, purpose, rule.name)
    prior = store.find(ident)
    return change.save(r.Proposal(id=ident, rev=prior.rev + 1 if prior else 1, project=store.project, run=run, purpose=purpose, occurrence=item.occurrence.ref, question=item.question, key=item.key, provider=rule.name, model=rule.model,
                                  simulated=rule.simulated, usage=asked.usage.id if asked.usage else None, proposed_at=now, **values))


def _verdict(item: Item, said: dict[str, Any], reason: str) -> dict[str, Any]:
    found = checks.cited(said["citations"], item.passages)
    if problem := checks.unusable(said["verdict"], found):
        return {"outcome": "unresolved", "reason": f"{problem} It said {said['verdict']}.", "citations": found}
    if said["verdict"] == tasks.UNCLEAR:
        return {"outcome": "unresolved", "reason": f"The model cannot tell. {reason}", "citations": found}
    return {"outcome": "proposed", "answer": said["verdict"], "reason": reason, "citations": found, "against": checks.against(said["verdict"], item.claim, item.passages, found, differs=item.differs, earlier=item.earlier)}


def _kind(item: Item, said: dict[str, Any], reason: str) -> dict[str, Any]:
    if said["kind"] == tasks.UNCLEAR:
        return {"outcome": "unresolved", "reason": f"The model cannot tell. {reason}"}
    if said["kind"] == "checkable" and not checks.quoted(said["quote"], item.sentence.text):
        return {"outcome": "unresolved", "reason": f"The answer calls it checkable and names words that are not in the sentence: “{said['quote'][:200]}”."}
    return {"outcome": "proposed", "answer": said["kind"], "reason": reason, "against": checks.doubts(said["kind"], item.claim)}


def _results(purpose: str, task: Task, asked: Asked) -> list[tuple[Item, dict[str, Any]]]:
    """What the answer says about every statement of the request, as far as it stands up to the checks."""
    if asked.status != "answered":
        return [(x, {"outcome": "unresolved", "reason": _unresolved(asked)}) for x in task.all]
    if purpose == "judge":
        return [(x, _verdict(x, asked.data, _reason(asked.data))) for x in task.all]
    names, rows = [f"S{n}" for n in range(1, len(task.items) + 1)], asked.data["answers"]
    if sorted(x["id"] for x in rows) != sorted(names):
        return [(x, {"outcome": "unresolved", "reason": "The answer cannot be used: it does not answer every sentence exactly once."}) for x in task.all]
    said = {x["id"]: x for x in rows}
    return [(x, _kind(x, said[name], _reason(said[name]))) for name, same in zip(names, task.items) for x in same]


def _reason(said: dict[str, Any]) -> str:
    return said["reason"].strip() or "The model gave no reason."


def run(config: Path, *, purpose: str, permissions: Path | None, provider: str | None = None, idents: list[str] = (), again: bool = False, limit: int = SHOWN, as_of: str | None = None, state_dir: Path | None = None,
        actor: str = "operator", clock: Clock = system_clock) -> Outcome:
    """Every answer is kept at once. Whatever is not asked, not answered or not usable stays with people."""
    project = load_project(config, state_dir=state_dir, permissions=permissions)
    rule = allowed(project, provider, purpose, clock)
    rows: list[r.Proposal] = []
    moment = moment_of(project, as_of, clock)
    with open_store(project, readonly=False, clock=clock) as store:
        todo, skipped = _todo(store, project, rule, purpose, moment, list(idents), again)
        _retire(store, assessor(store, project, moment), actor)
        chosen, stopped, asked = todo[:limit], "", 0
        before = {u.ref for u in store.heads("usage")}
        if chosen:
            work = store.start_run("assist", digest([purpose, rule.name, store.last_event()[0]]), owner=actor)
            interrupted(store, actor=actor)
            client = provider_for(rule)
            for ordinal, task in enumerate(chosen, 1):
                def keep(change: Change, asked: Asked, task: Task = task) -> None:
                    rows.extend(_write(store, change, item, purpose, work.id, rule, asked, utc_text(store.clock()), **values) for item, values in _results(purpose, task, asked))
                answer = ask(store, work, rule, project.permissions.digest, client, task.ask, ordinal=ordinal, actor=actor, keep=keep)
                asked = ordinal if answer.status != "limit" else asked
                if answer.status == "cancelled":
                    work.finish("cancelled", {"asked": asked})
                    raise Cancelled(f"stopped after {count(asked, 'request')}, the answers so far are kept")
                if answer.final:
                    stopped = answer.detail
                    break
            work.finish("completed", {"asked": asked, **({"stopped": stopped} if stopped else {})})
        mine = [u for u in store.heads("usage") if u.ref not in before and u.provider == rule.name]
        used = totals(mine).get(rule.name)
        result = {"provider": rule.name, "model": rule.model, "simulated": rule.simulated, "purpose": purpose, "proposals": [described(store, p) for p in rows], "skipped": skipped, "stopped": stopped or None,
                  "left": len(todo) - asked, "usage": used}
        lines = [f"Asked {rule.name} ({rule.model}) about {count(len(rows), 'statement')}" if rows else "Nothing was asked", *_table(result["proposals"]), *([f"Stopped: {stopped}"] if stopped else []), *_skipped(skipped)]
        if result["left"]:
            lines.append(f"{count(result['left'], 'request')} left")
        if used:
            lines.append(_told(rule.name, used))
        if rows:
            lines.append("These are suggestions. Nothing was decided." + (" No model gave them." if rule.simulated else ""))
    return Outcome("assist run", result, lines, "incomplete" if stopped else "ok")


def _retire(store: Store, worker: Assessor, actor: str) -> None:
    """Suggestions about a former state of a statement, its evidence or the instructions stay in the history only."""
    known = {p.id for p in suggesting.live(store, worker)}
    if old := [p for places in suggesting.current(store).values() for p in places if p.id not in known]:
        with store.change("assist", actor=actor, reason="Suggestions about a former state") as change:
            for item in old:
                change.save(replace(item, status="outdated", remark="The statement, its evidence or the question changed."))


def described(store: Store, item: r.Proposal) -> dict[str, Any]:
    occurrence = store.get(r.split_ref(item.occurrence)[0])
    return {**r.to_wire(item), "place": title(store, occurrence.id), "text": store.get(occurrence.claim).text}


def _table(rows: Iterable[dict[str, Any]]) -> list[str]:
    lines = []
    listed = list(rows)
    for row in listed[:SHOWN]:
        by = f", {row['actor']}" if row["actor"] else ""
        state = "" if row.get("current", True) else f"  {row['status'] if row['status'] != 'open' else 'out of date'}{by}"
        lines += [f"{row['text'][:160]}", f"  {row['place']}  {row['id']}{state}", f"  {(row['answer'] + '. ') if row['answer'] else ''}{row['reason'][:300]}"]
        lines += [f"    {c['passage']}: “{c['quote'][:200]}”" for c in row["citations"] if c["status"] == "verbatim"] + [f"    Against it: {x[:300]}" for x in row["against"]]
    if len(listed) > SHOWN:
        lines.append(f"{len(listed) - SHOWN} more in --json")
    return lines


def listing(config: Path, *, old: bool = False, state_dir: Path | None = None, clock: Clock = system_clock) -> Outcome:
    """Suggestions that count now. `old` adds those that a person settled, and those about a former state."""
    project = load_project(config, state_dir=state_dir)
    with open_store(project, clock=clock) as store:
        now = {p.id: p for p in suggesting.live(store, assessor(store, project, moment_of(project, None, clock)))} if store.count("proposal") else {}
        places = suggesting.by_place(now.values())
        found = [{**described(store, p), "current": p.id in now, "disputed": p.id in now and suggesting.disputed(places[r.split_ref(p.occurrence)[0], p.question])} for p in store.heads("proposal") if old or p.id in now]
    found.sort(key=lambda x: (not x["current"], not x["disputed"], x["outcome"] != "proposed", x["place"], x["question"] or "", x["provider"]))
    live = [x for x in found if x["current"]]
    lines = [f"{count(sum(x['outcome'] == 'proposed' for x in live), 'suggestion')}, {sum(x['disputed'] for x in live)} disputed, {count(sum(x['outcome'] != 'proposed' for x in live), 'statement')} without a usable answer", *_table(found)]
    return Outcome("assist list", {"proposals": found}, lines, suppressed=max(0, len(found) - SHOWN))


def _told(name: str, used: dict[str, Any]) -> str:
    cost = f", {used['cost']} {used['currency']}" if used["currency"] else ""
    return f"{name}: {count(used['calls'], 'request')}, {used['input_tokens']:,} tokens in, {used['output_tokens']:,} out{cost}" + (f". {used['estimated']} not reported, counted with the most that they can have used" if used["estimated"] else "")


def usage(config: Path, *, permissions: Path | None = None, state_dir: Path | None = None, clock: Clock = system_clock) -> Outcome:
    """What was sent, what it used and what is left of the limits."""
    project = load_project(config, state_dir=state_dir, permissions=permissions)
    with open_store(project, clock=clock) as store:
        items = sorted(store.heads("usage"), key=lambda u: store.order(u.id + "@1"))
        known = totals(items)
        rows = [r.to_wire(u) for u in items]
        left, ends = {}, {}
        for rule in project.permissions.assistance if project.permissions else ():
            used, ends[rule.name] = spent(rule.name, items), ending(rule.until)
            left[rule.name] = {"calls": max(0, rule.calls - used.calls), "input_tokens": max(0, rule.input_tokens - used.input_tokens), "output_tokens": max(0, rule.output_tokens - used.output_tokens),
                               "cost": written(max(rule.cost - used.cost, rule.cost * 0)), "currency": rule.currency, "until": rule.until.isoformat()}
    lines = [_told(name, used) + (" (simulated)" if used["simulated"] else "") for name, used in known.items()] or ["No model was ever asked."]
    for name, x in left.items():
        lines.append(f"  {name} may use {count(x['calls'], 'more request')}, {x['input_tokens']:,} tokens in, {x['output_tokens']:,} out" + (f", {x['cost']} {x['currency']}" if x["currency"] else "") + f" until {ends[name]}")
    return Outcome("assist usage", {"requests": rows, "totals": known, "left": left}, lines)


def check(config: Path, *, permissions: Path | None, provider: str | None = None, state_dir: Path | None = None, actor: str = "operator", clock: Clock = system_clock) -> Outcome:
    """Send one question about an invented product, to see whether the provider answers in the form that is asked for."""
    project = load_project(config, state_dir=state_dir, permissions=permissions)
    rule = allowed(project, provider, None, clock)
    with open_store(project, readonly=False, clock=clock) as store:
        work = store.start_run("assist", digest(["check", rule.name, store.last_event()[0]]), owner=actor)
        interrupted(store, actor=actor)
        answer = ask(store, work, rule, project.permissions.digest, provider_for(rule), tasks.checking(), ordinal=1, actor=actor)
        work.finish("cancelled" if answer.status == "cancelled" else "completed", {"asked": int(answer.usage is not None)})
        used = totals([answer.usage]).get(rule.name) if answer.usage else None
    fine = answer.status == "answered"
    lines = [f"{rule.name} ({rule.model}) answered in the right form: {answer.data['verdict']}" if fine else _unresolved(answer) if answer.status in TOLD else f"Nothing was sent: {answer.detail}", *([_told(rule.name, used)] if used else []), "No text of the project was sent."]
    return Outcome("assist check", {"provider": rule.name, "model": rule.model, "status": answer.status, "detail": answer.detail, "answer": answer.data, "usage": used}, lines, "ok" if fine else "incomplete")
