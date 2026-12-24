"""What a person does with a suggestion. Taking it over is a decision of that person, recorded like any other."""
from __future__ import annotations

from collections.abc import Iterable
from dataclasses import replace
from pathlib import Path

from ..domain import records as r
from ..domain.errors import Conflict, InvalidInput
from ..domain.people import person
from ..project import load_project
from ..storage.store import Clock, Store, system_clock
from . import suggesting
from .auditing import assessor, evaluated, inputs, moment_of
from .outcome import Outcome
from .reviewing import record, sort
from .workspace import open_store

ALONE = ("supported", "contradicted", "conflict", "insufficient")  # verdicts that a person can record in one step


def _named(store: Store, idents: Iterable[str]) -> list[r.Proposal]:
    found = []
    for ident in dict.fromkeys(idents):
        item = store.get(ident)
        if item.kind != "proposal":
            raise InvalidInput(f"name a suggestion, {ident} is a {item.kind}")
        if item.status != "open":
            raise Conflict(f"{item.id} is {item.status}{f'. {item.remark}' if item.remark else ''}")
        found.append(item)
    return found


def _target(store: Store, item: r.Proposal) -> tuple[str, str | None]:
    """What a decision would settle. A verdict is about one place, and the kind of a statement holds for all of its places."""
    place = r.split_ref(item.occurrence)[0]
    return (place, item.question) if item.purpose == "judge" else (r.split_ref(store.get(place).claim)[0], None)


def _acceptable(store: Store, item: r.Proposal, live: list[r.Proposal], actor: str) -> None:
    """Only what nothing speaks against can be taken over without looking at the evidence anew."""
    if item.outcome != "proposed":
        raise Conflict(f"{item.id} has no answer. {item.reason}")
    if person(actor) in (person(item.provider), person(item.model)):
        raise Conflict("a model cannot agree with itself, a person has to decide")
    if item.id not in {p.id for p in live}:
        raise Conflict(f"{item.id} is about a former state of the statement or its evidence, ask again with kazproof assist run")
    other = next((p for p in live if p.outcome == "proposed" and p.answer != item.answer and p.purpose == item.purpose and _target(store, p) == _target(store, item)), None)
    if item.against or other:
        why = item.against[0] if item.against else f"{other.provider} says {other.answer}."
        raise Conflict(f"{item.id} is disputed. {why} Look at the evidence and use kazproof review {'decide' if item.purpose == 'judge' else 'classify'}")
    if item.purpose == "judge" and item.answer not in ALONE:
        raise Conflict(f"{item.id} says {item.answer}. Decide with kazproof review decide what that means for the whole statement")


def accept(config: Path, idents: list[str], *, reason: str, actor: str, as_of: str | None = None, state_dir: Path | None = None, clock: Clock = system_clock) -> Outcome:
    project = load_project(config, state_dir=state_dir)
    if not reason.strip():
        raise InvalidInput("a decision needs a reason")
    moment = moment_of(project, as_of, clock)
    with open_store(project, readonly=False, clock=clock) as store:
        found = _named(store, idents)
        if evaluated(store) != inputs(store, project, moment):
            raise Conflict("sources, statements or rules changed since the last evaluation, run kazproof watch first")
        worker = assessor(store, project, moment)
        live = suggesting.live(store, worker)
        for item in found:
            _acceptable(store, item, live, actor)
        for place, item in {_target(store, p): p for p in reversed(found)}.items():  # Several models can say the same about one statement. It is decided once.
            if item.purpose == "judge":
                record(store, [a for a in worker.assess(place[0]) if a.question == item.question], item.answer, reason.strip(), actor, proposal=item)
            else:
                sort(store, [store.get(place[0])], item.answer, reason.strip(), actor, proposal=item)
        rows = [r.to_wire(store.get(p.id)) for p in found]
    return Outcome("assist accept", {"proposals": rows}, [f"{x['answer']}  {x['occurrence']}  decided by {actor}" for x in rows])


def dismiss(config: Path, idents: list[str], *, reason: str, actor: str, state_dir: Path | None = None, clock: Clock = system_clock) -> Outcome:
    """The statement goes on waiting for a person. The same model is not asked the same again."""
    project = load_project(config, state_dir=state_dir)
    if not reason.strip():
        raise InvalidInput("say why the suggestion is no use")
    with open_store(project, readonly=False, clock=clock) as store:
        found = _named(store, idents)
        with store.change("assist", actor=actor, reason=reason.strip()) as change:
            rows = [r.to_wire(change.save(replace(p, status="dismissed", actor=actor, remark=reason.strip()))) for p in found]
    return Outcome("assist dismiss", {"proposals": rows}, [f"dismissed  {x['id']}" for x in rows])
