"""Decisions by people. They rest on the evidence that is current at that moment and nothing else."""
from __future__ import annotations

from dataclasses import replace
from pathlib import Path
from typing import Any

from ..domain import records as r
from ..domain.errors import Conflict, InvalidInput
from ..domain.wire import utc_text
from ..evidence.assess import Assessment, decision_id
from ..project import load_project
from ..storage.store import Clock, Store, system_clock
from .auditing import assessor, evaluated, finding_for, inputs, moment_of, waiting
from .outcome import Outcome, printable
from .tracing import title
from .workspace import open_store


def places(store: Store, ident: str) -> tuple[list[str], str | None]:
    """Occurrences behind an ID, and the question if a decision was named."""
    record = store.get(ident)
    if record.kind == "claim":
        return [o.id for o in store.referrers(record.id, kind="occurrence", role="claim") if o.state != "removed"], None
    if record.kind == "occurrence":
        return [record.id], None
    if record.kind == "decision":
        return [r.split_ref(record.occurrence)[0]], record.question
    raise InvalidInput(f"name a claim, occurrence or decision, {ident} is a {record.kind}")


def queue(config: Path, *, state_dir: Path | None = None) -> Outcome:
    project = load_project(config, state_dir=state_dir)
    with open_store(project) as store:
        rows = []
        for packets in waiting(store).values():
            for packet in packets:
                items = dict.fromkeys(packet.items)
                occurrence = store.get(next(r.split_ref(i)[0] for i in items if i.startswith("occ:")))
                decision = next((store.get(i) for i in items if i.startswith("decision:")), None)
                rows.append({"packet": packet.id, "occurrence": occurrence.id, "claim": r.split_ref(occurrence.claim)[0], "place": title(store, occurrence.id),
                             "text": store.get(occurrence.claim).text, "question": decision.question if decision else None,
                             "earlier": decision.verdict if decision else None, "decided_by": decision.actor if decision else None, "reason": packet.reason})
        seen = {(x["occurrence"], x["question"]) for x in rows}
        for decision in store.heads("decision"):  # Never decided, because no rule applies to prose.
            occurrence = store.get(r.split_ref(decision.occurrence)[0])
            if decision.method == "unjudged" and occurrence.state != "removed" and (occurrence.id, decision.question) not in seen:
                rows.append({"packet": None, "occurrence": occurrence.id, "claim": r.split_ref(occurrence.claim)[0], "place": title(store, occurrence.id),
                             "text": store.get(occurrence.claim).text, "question": decision.question, "earlier": None, "decided_by": None,
                             "reason": decision.reason})
    rows.sort(key=lambda x: (x["packet"] is None, x["place"], x["question"] or ""))
    lines = [f"{len(rows)} wait for a person"]
    for row in rows:
        lines += [f"{printable(row['text'])[:160]}", f"  {printable(row['place'])}  {row['question']}  {row['claim']}",
                  f"  {'was ' + row['earlier'] + ' by ' + row['decided_by'] + '. ' if row['earlier'] else ''}{printable(row['reason'])[:300]}"]
    return Outcome("review list", {"items": rows}, lines)


def _decided(store: Store, item: Assessment, verdict: str, reason: str, actor: str, now: str) -> r.Decision:
    ident = decision_id(item.occurrence.id, item.question)
    prior = store.find(ident)
    evidence = tuple(e.ref for e in item.records if e.kind == "evidence")
    found = [e for e in item.records if e.kind == "evidence" and e.status in ("resolved", "moved")]
    if verdict in ("supported", "contradicted") and not found:
        raise Conflict(f"{item.occurrence.id} has no evidence that can be read now, add some with kazproof claims or decide insufficient")
    rule = item.ruling.verdict if item.ruling and item.claim.predicate else None
    superseded = item.decision.supersedes if item.decision else None
    return r.Decision(id=ident, rev=prior.rev + 1 if prior else 1, project=store.project, occurrence=item.occurrence.ref, question=item.question,
                      verdict=verdict, reason=reason, method="review", actor=actor, role="reviewer", decided_at=now, evidence=evidence, basis="reviewed",
                      supersedes=superseded, dependency_key=item.key, expires_at=item.ruling.expires_at if item.ruling else None,
                      decision_owner=item.ruling.owner if item.ruling else None, extra={"rule": rule} if rule and rule != verdict else None)


def decide(config: Path, ident: str, *, verdict: str, reason: str, question: str | None = None, as_of: str | None = None, state_dir: Path | None = None,
           actor: str, clock: Clock = system_clock) -> Outcome:
    project = load_project(config, state_dir=state_dir)
    moment = moment_of(project, as_of, clock)
    if not reason.strip():
        raise InvalidInput("a decision needs a reason")
    with open_store(project, readonly=False, clock=clock) as store:
        if evaluated(store) != inputs(store, project, moment):
            raise Conflict("sources, statements or rules changed since the last evaluation, run kazproof watch first")
        idents, named = places(store, ident)
        question = question or named
        worker, pending, now = assessor(store, project, moment), waiting(store), utc_text(store.clock())
        items = [a for i in idents for a in worker.assess(i) if a.question and question in (None, a.question)]
        if not items:
            raise InvalidInput(f"{ident} has no evidence for {question or 'any question'}")
        if len({a.question for a in items}) > 1:
            raise InvalidInput(f"name one --question, {ident} answers {', '.join(sorted({a.question for a in items}))}")
        if any(a.state == "gone" for a in items):
            raise Conflict("the statement is no longer in its document, record the removal with kazproof claims")
        decisions = [_decided(store, a, verdict, reason.strip(), actor, now) for a in items]
        with store.change("review", actor=actor, reason=reason.strip()) as change:
            for item, decision in zip(items, decisions):
                for record in item.records:
                    if record.kind != "decision":
                        change.save(record)
                change.put(decision)
                finding = finding_for(store, replace(item, decision=decision, state="revised"))
                if finding is not None:
                    change.save(finding)
                for packet in pending.get(item.occurrence.id, ()):
                    if any(i.startswith(decision.id) for i in packet.items):
                        change.save(replace(packet, status="answered", assignee=actor))
        rows: list[dict[str, Any]] = [r.to_wire(d) for d in decisions]
    lines = [f"{d.verdict}  {d.question}  {d.occurrence}" for d in decisions]
    lines += [f"  A rule would have decided {d.extra['rule']}" for d in decisions if d.extra]
    return Outcome("review decide", {"decisions": rows}, lines)
