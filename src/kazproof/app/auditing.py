"""Evaluate statements against the newest snapshots and keep decisions, findings and review work current."""
from __future__ import annotations

from collections import Counter
from collections.abc import Callable, Iterable
from dataclasses import replace
from pathlib import Path
from typing import Any

from ..domain import records as r
from ..domain.errors import Cancelled, InvalidInput
from ..domain.wire import digest, is_time, plain, utc_text
from ..evidence.assess import ENGINE, SEVERITIES, Assessment, Assessor
from ..project import Project, Rule, load_project
from ..storage.store import Change, Clock, Store, system_clock
from .capture import completeness, current_view, latest_snapshot, source_record, take, view_of
from .outcome import Outcome, table
from .workspace import open_store

BATCH = 1000
CLOSED = ("closed", "withdrawn", "accepted")


def cancelled() -> bool:
    """Checked between batches. Tests and signal handlers replace it."""
    return False


def moment_of(project: Project, value: str | None, clock: Clock) -> str:
    """Evaluation time: the configured instant, an explicit one, or `now`."""
    if value is None:
        return utc_text(project.as_of)
    if value == "now":
        return utc_text(clock())
    if not is_time(value):
        raise InvalidInput("--as-of expects a UTC time such as 2027-07-01T00:00:00Z, or now")
    return value


def rule_wire(rule: Rule) -> dict[str, Any]:
    return {"id": rule.id, "question": rule.question, "within": rule.within, "authority": list(rule.authority), "targets": list(rule.targets),
            "require_approval": rule.require_approval}


def policy_digest(project: Project) -> str:
    """Rules and source meaning. Local paths are left out, so another machine computes the same value."""
    return digest([plain(project.languages), [plain(source_record(project, s)) for s in project.sources],
                   [rule_wire(x) for x in project.rules]])


def assessor(store: Store, project: Project, moment: str, *, reuse: bool = False) -> Assessor:
    return Assessor(store, [source_record(project, s) for s in project.sources], project.rules, moment,
                    current=lambda source: current_view(store, source), older=lambda ident: view_of(store, store.get(ident)), reuse=reuse)


def finding_for(store: Store, item: Assessment) -> r.Finding | None:
    """Open, reopen or move a finding with its decision. A correction never closes it here."""
    decision = item.decision
    ident = r.make_id("finding", decision.id)
    found = store.find(ident)
    extra = plain(item.claim.extra) if item.claim.extra else {}
    if item.state == "gone":
        if found is not None and found.status not in (*CLOSED, "awaiting_verification"):
            return replace(found, status="awaiting_verification", reason=item.reasons[0], extra={"key": decision.dependency_key})
        return None
    if decision.verdict in ("contradicted", "conflict"):
        if found is not None and (found.extra or {}).get("key") == decision.dependency_key:
            return None
        if found is None and decision.supersedes and decision.method == "carried":
            return None  # The imported finding already describes it.
        kind = "conflict" if decision.verdict == "conflict" else "contradiction"
        severity = extra.get("severity") if extra.get("severity") in SEVERITIES else "Medium"
        owner = decision.decision_owner or "unassigned"
        fields = dict(type=kind, severity=severity, title=item.claim.text[:300], owner=owner, actual=decision.reason,
                      impact=extra.get("impact") or "Not stated. Severity is the default until a reviewer sets it.",
                      extra={"key": decision.dependency_key})
        if found is None:
            return r.Finding(id=ident, rev=1, project=store.project, decisions=(decision.id,), status="open", **fields)
        reopened = found.status in (*CLOSED, "awaiting_verification")
        keep = {k: getattr(found, k) for k in ("severity", "impact", "owner")} if not reopened or found.severity != "Medium" else {}
        return replace(found, status="open" if reopened else found.status, reason="The evidence contradicts the statement again." if reopened else found.reason,
                       **{**fields, **keep})
    if found is not None and found.status not in (*CLOSED, "awaiting_verification") and decision.verdict in ("supported", "partial"):
        return replace(found, status="awaiting_verification", reason="The newest evidence no longer contradicts the statement.",
                       extra={"key": decision.dependency_key})
    return None


def packet_id(item: Assessment) -> str | None:
    if item.state not in ("stale", "gone"):
        return None
    proof = [e.ref for e in item.records if e.kind == "evidence"] if item.state == "stale" else None
    return r.make_id("packet", item.decision.id if item.decision else item.occurrence.id, item.decision.ref if item.decision else None,
                     item.state, proof)


def packet_for(store: Store, item: Assessment, run: str, ordinal: int) -> r.Packet | None:
    """Review work for a decision that no longer rests on its evidence. The same change never creates it twice."""
    proof = [e.ref for e in item.records if e.kind == "evidence"]
    ident = packet_id(item)
    found = store.find(ident)
    if found is not None:  # An answered packet stays answered. One that expired is needed again.
        return replace(found, status="open", assignee=None) if found.status == "expired" else None
    items = ([item.decision.ref] if item.decision else []) + [item.occurrence.ref, *proof]
    return r.Packet(id=ident, rev=1, project=store.project, run=run, ordinal=ordinal, items=tuple(items), purpose="recheck",
                    reason=("Changed evidence. " if item.state == "stale" else "Lost statement. ") + "; ".join(item.reasons)[:1000])


def waiting(store: Store) -> dict[str, list[r.Packet]]:
    """Open recheck work by occurrence."""
    result: dict[str, list[r.Packet]] = {}
    for status in ("open", "claimed"):
        for packet in map(store.get, store.lookup("status", status, kind="packet")):
            if packet.purpose == "recheck":
                result.setdefault(next(r.split_ref(i)[0] for i in packet.items if i.startswith("occ:")), []).append(packet)
    return result


def write(store: Store, change: Change, items: Iterable[Assessment], run: str, ordinal: int, pending: dict[str, list[r.Packet]]) -> None:
    """Persist one batch. Recheck work that no longer matches the state expires."""
    items = list(items)
    needed = {packet_id(item) for item in items}
    for ident in {item.occurrence.id for item in items}:
        for packet in pending.get(ident, ()):
            if packet.id not in needed:
                change.save(replace(packet, status="expired"))
    for item in items:
        for record in item.records:
            change.save(record)
        if item.decision is None:
            continue
        if (finding := finding_for(store, item)) is not None:
            change.save(finding)
        if item.state in ("stale", "gone") and (packet := packet_for(store, item, run, ordinal)) is not None:
            change.save(packet)


def inputs(store: Store, project: Project, moment: str) -> dict[str, Any]:
    """Everything that decides the outcome of an evaluation. Equal inputs give equal decisions."""
    snapshots = {s.id: v.id if (v := latest_snapshot(store, r.named_id("source", s.id))) else None for s in project.sources}
    version = store.last_change(("claim", "selector", "binding"))
    return {"engine": ENGINE, "policy": policy_digest(project), "moment": moment, "snapshots": snapshots, "statements": version}


def evaluate(store: Store, project: Project, moment: str, *, actor: str, reuse: bool = False, only: Iterable[str] | None = None,
             operation: str = "audit", seen: Callable[[Assessment], None] | None = None) -> str:
    """Assess occurrences in durable batches. Repeating an interrupted run continues behind the last batch."""
    idents = sorted(only) if only is not None else store.ids("occurrence")
    with store.change("sources", actor=actor, reason="Configured sources") as change:
        for source in project.sources:
            change.save(source_record(project, source))
    basis = inputs(store, project, moment)
    run = store.start_run(operation, digest([basis, operation, reuse, idents if only is not None else None]), owner=actor)
    worker, pending = assessor(store, project, moment, reuse=reuse), waiting(store)
    for start in range(0, len(idents), BATCH):
        batch = idents[start:start + BATCH]
        if seen is None and start + len(batch) <= run.cursor:
            continue
        if cancelled():
            raise Cancelled(f"stopped after {run.cursor} of {len(idents)} statements, repeat the command to continue")
        items = [a for ident in batch for a in worker.assess(ident)]
        with store.change(operation, actor=actor, reason=f"Evaluated at {moment}") as change:
            write(store, change, items, run.id, start + 1, pending)
            run.advance(max(run.cursor, start + len(batch)), {"evaluated": start + len(batch)})
        for item in items:
            if seen is not None:
                seen(item)
    # The rules are kept with the result, so a later run can tell which of them changed.
    run.finish("completed", {"evaluated": len(idents), **basis, "rules": [rule_wire(x) for x in project.rules]})
    return run.id


def ensure(store: Store, project: Project, moment: str, *, actor: str) -> None:
    """Evaluate unless a completed run already used exactly these inputs."""
    if evaluated(store) != inputs(store, project, moment):
        evaluate(store, project, moment, actor=actor)


def evaluated(store: Store) -> dict[str, Any] | None:
    """Inputs of the newest completed evaluation."""
    for run in reversed(store.runs()):
        if run.status == "completed" and run.operation in ("audit", "watch"):
            return {k: plain(run.stats[k]) for k in ("engine", "policy", "moment", "snapshots", "statements")}
    return None


def standing(store: Store) -> dict[str, Any]:
    """Totals of the current state, computed from the records alone."""
    verdicts: Counter[str] = Counter()
    basis: Counter[str] = Counter()
    decided = set()
    superseded = {older for d in store.heads("decision") if d.supersedes and (older := r.split_ref(d.supersedes)[0]) != d.id}
    for decision in store.heads("decision"):
        if decision.id in superseded:
            continue
        decided.add(r.split_ref(decision.occurrence)[0])
        verdicts[decision.verdict] += 1
        basis[decision.basis] += 1
    places: Counter[str] = Counter()
    linked: Counter[str] = Counter()
    for occurrence in store.heads("occurrence"):
        if occurrence.state != "removed":
            places[occurrence.status] += 1
            linked["decided" if occurrence.id in decided else "unlinked"] += 1
    findings = Counter(f.status for f in store.heads("finding"))
    severity = Counter(f.severity for f in store.heads("finding") if f.status not in CLOSED)
    owners = Counter(f.owner for f in store.heads("finding") if f.status not in CLOSED)
    evidence = Counter(e.status for e in store.heads("evidence"))
    review = sum(p.status == "open" for p in store.heads("packet"))
    sort = lambda c: dict(sorted(c.items()))  # noqa: E731
    return {"verdicts": sort(verdicts), "basis": sort(basis), "occurrences": sort(places), "unlinked": linked["unlinked"],
            "findings": sort(findings), "severity": sort(severity), "owners": sort(owners), "evidence": sort(evidence), "review": review}


def incomplete(state: dict[str, Any]) -> bool:
    """True while something required is unknown, unresolved or waiting for a reviewer."""
    return bool(state["verdicts"].get("insufficient") or state["verdicts"].get("partial") or state["unlinked"] or state["review"]
                or any(n for k, n in state["occurrences"].items() if k != "resolved")
                or any(n for k, n in state["evidence"].items() if k not in ("resolved", "moved")))


def open_findings(state: dict[str, Any]) -> int:
    return sum(n for k, n in state["findings"].items() if k not in CLOSED)


def audit(config: Path, *, as_of: str | None = None, capture: bool = True, state_dir: Path | None = None, actor: str = "operator",
          clock: Clock = system_clock) -> Outcome:
    project = load_project(config, state_dir=state_dir)
    moment = moment_of(project, as_of, clock)
    with open_store(project, readonly=False, clock=clock) as store:
        reports = take(store, project, project.sources, actor=actor) if capture else []
        run = evaluate(store, project, moment, actor=actor)
        state = standing(store)
    gaps = [{"source": x["source"], **g} for x in reports for g in x["gaps"]]
    partial = incomplete(state) or completeness(reports) != "complete"
    opened = open_findings(state)
    lines = [f"Evaluated at {moment}", *table([*state["verdicts"].items(), ("open findings", opened), ("not linked", state["unlinked"]),
                                               ("waiting for review", state["review"])])]
    if partial:
        lines.append("Incomplete. Use kazproof explain with a claim, or --json for every gap.")
    return Outcome("audit", {"moment": moment, "state": state, "gaps": gaps}, lines, "findings" if opened else "ok",
                   completeness="partial" if partial else "complete", run=run,
                   revisions={x["source"]: x["revision"] for x in reports if x["revision"]}, diagnostics=gaps)


def explain(config: Path, ident: str, *, as_of: str | None = None, state_dir: Path | None = None, clock: Clock = system_clock) -> Outcome:
    """Passages, evidence, alternatives and history behind the current answer."""
    project = load_project(config, state_dir=state_dir)
    moment = moment_of(project, as_of, clock)
    with open_store(project, clock=clock) as store:
        record = store.get(ident)
        if record.kind == "finding":
            record = store.get(record.decisions[0])
        if record.kind == "decision":
            record = store.get(r.split_ref(record.occurrence)[0])
        if record.kind == "occurrence":
            occurrences, claim = [record], store.get(record.claim)
        elif record.kind == "claim":
            occurrences, claim = store.referrers(record.id, kind="occurrence", role="claim"), record
        else:
            raise InvalidInput("explain expects a claim, occurrence, decision or finding ID")
        worker = assessor(store, project, moment)
        places, lines = [], [claim.text, *table([("claim", claim.ref), ("scope", _scope(claim.scope)),
                                                 ("states", _predicate(claim))])]
        for occurrence in occurrences:
            items = worker.assess(occurrence.id)
            place = {"occurrence": r.to_wire(occurrence), "questions": []}
            lines.append(f"{occurrence.locator.label() if occurrence.locator.path else occurrence.path}  {occurrence.language}  {occurrence.status}")
            for item in items:
                place["questions"].append(_question(store, item))
                if item.decision is None:
                    continue
                lines.append(f"  {item.question}: {item.decision.verdict}{'' if item.state == 'fresh' else f' ({item.state})'}  {item.decision.reason}")
                lines += [f"    changed: {x}" for x in item.reasons]
                for ref in item.decision.evidence:
                    evidence = next((e for e in item.records if e.kind == "evidence" and e.ref == ref), None) or store.get(ref)
                    where = evidence.locator.label() if evidence.locator else evidence.status
                    lines.append(f"    {where}  {' '.join(evidence.excerpt.split())[:160]}")
                lines += [f"    set aside: {why}" for _, why in (item.ruling.set_aside if item.ruling else ())]
            places.append(place)
        result = {"claim": r.to_wire(claim), "moment": moment, "occurrences": places}
    return Outcome("explain", result, lines)


def _question(store: Store, item: Assessment) -> dict[str, Any]:
    ident = item.decision.id if item.decision else None
    return {"question": item.question, "state": item.state, "reasons": list(item.reasons),
            "decision": r.to_wire(item.decision) if item.decision else None,
            "evidence": [r.to_wire(e) for e in item.records if e.kind == "evidence"],
            "set_aside": [{"evidence": c.name, "source": c.source.name, "reason": why} for c, why in (item.ruling.set_aside if item.ruling else ())],
            "history": [{"revision": d.rev, "verdict": d.verdict, "reason": d.reason, "actor": d.actor, "decided_at": d.decided_at}
                        for d in (store.history(ident) if ident else ())],
            "findings": [r.to_wire(f) for f in (store.referrers(ident, kind="finding") if ident else ())]}


def _scope(scope: Any) -> str:
    parts = [f"{k} {', '.join(v)}" for k, v in sorted(scope.dims.items())]
    if scope.effective_from or scope.effective_to:
        parts.append(f"from {scope.effective_from or 'the start'} until {scope.effective_to or 'further notice'}")
    return "; ".join(parts) or "not stated"


def _predicate(claim: r.Claim) -> str:
    p = claim.predicate
    return f"{p.subject} {p.operator} {p.value}{' ' + p.unit if p.unit else ''}" if p else "prose without a checkable value"
