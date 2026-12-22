"""Evaluate statements against the newest snapshots and keep decisions, findings and review work current."""
from __future__ import annotations

from collections import Counter
from collections.abc import Callable, Iterable, Mapping
from dataclasses import replace
from pathlib import Path
from typing import Any

from ..domain import records as r
from ..domain.errors import Cancelled, InvalidInput
from ..domain.wire import digest, is_time, plain, utc_text
from ..evidence.assess import ENGINE, SEVERITIES, Assessment, Assessor, decision_id
from ..evidence.links import WITHDRAWN, decisions, proofs
from ..observe import affected
from ..project import Project, Rule, load_project
from ..storage.store import Change, Clock, Store, system_clock
from . import comparing, extracting, linking, surface
from .capture import completeness, current_view, latest_snapshot, source_record, take, view_of
from .outcome import Outcome, count, table
from .policy import moment_of, policy_digest, rule_wire
from .tracing import title
from .workspace import open_store

BATCH = 1000
CLOSED = ("closed", "withdrawn", "accepted")


def cancelled() -> bool:
    """Checked between batches. Tests and signal handlers replace it."""
    return False


def assessor(store: Store, project: Project, moment: str, *, reuse: bool = False) -> Assessor:
    return Assessor(store, [source_record(project, s) for s in project.sources], project.rules, moment,
                    current=lambda source: current_view(store, source), older=lambda ident: view_of(store, store.get(ident)), reuse=reuse,
                    looked={r.named_id("source", k): v for k, v in (evaluated(store) or {}).get("snapshots", {}).items() if v}, max_age=project.max_age_days)


def _rules(store: Store, item: Assessment) -> bool:
    return store.get(item.occurrence.source).role == "obligation"


def _product(item: Assessment) -> dict[str, str]:
    """The state of the product that the decision rests on."""
    return {e.id: e.content_digest or e.status for e in item.records if e.kind == "evidence"}


def _same_product(store: Store, item: Assessment, found: r.Finding) -> r.Finding | None:
    """A defect of the product stays open if only the policy was edited. A person has to confirm that the duty was lifted."""
    before = (found.extra or {}).get("product")
    if not before or not _rules(store, item):
        return None
    now = _product(item)
    held = {i: now.get(i) or ((e := store.find(i)) and (e.content_digest or e.status)) for i in before}
    if held != dict(before):
        return None
    done = "was removed from the policy" if item.state == "gone" else "was changed in the policy"
    return replace(found, reason=f"The duty {done}, the product is the same. A person has to confirm that the duty was lifted.", extra={**plain(found.extra), "key": "policy"})


def finding_for(store: Store, item: Assessment) -> r.Finding | None:
    """Open, reopen or move a finding with its decision. A correction never closes it here."""
    decision = item.decision
    ident = r.make_id("finding", decision.id)
    found = store.find(ident)
    extra = plain(item.claim.extra) if item.claim.extra else {}
    waits = found is not None and found.status not in (*CLOSED, "awaiting_verification")
    if waits and decision.method != "review" and (item.state == "gone" or decision.verdict not in ("contradicted", "conflict")) and (kept := _same_product(store, item, found)):
        return kept
    if item.state == "gone":
        if waits:
            # Without the key of the decision, the finding opens again if the same wrong statement returns.
            return replace(found, status="awaiting_verification", reason=item.reasons[0], extra={"key": "gone"})
        return None
    if decision.method == WITHDRAWN and waits:
        return replace(found, status="awaiting_verification", reason=decision.reason, extra={"key": decision.dependency_key})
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
                      extra={"key": decision.dependency_key, **({"product": _product(item)} if _rules(store, item) else {})})
        if found is None:
            return r.Finding(id=ident, rev=1, project=store.project, decisions=(decision.id,), status="open", **fields)
        reopened = found.status in (*CLOSED, "awaiting_verification")
        keep = {k: getattr(found, k) for k in ("severity", "impact", "owner")} if not reopened or found.severity != "Medium" else {}
        return replace(found, status="open" if reopened else found.status, reason="The evidence contradicts the statement again." if reopened else found.reason,
                       **{**fields, **keep})
    if waits and decision.verdict in ("supported", "partial"):
        return replace(found, status="awaiting_verification", reason="The newest evidence no longer contradicts the statement.",
                       extra={"key": decision.dependency_key})
    return None


def packet_id(item: Assessment) -> str | None:
    if item.state not in ("stale", "gone"):
        return None
    if item.state == "gone":  # One loss, one packet, whatever its evidence or its page does afterwards.
        return r.make_id("packet", item.occurrence.id, item.question, "gone", item.occurrence.snapshot, plain(item.occurrence.locator))
    return r.make_id("packet", item.decision.ref, "stale", [e.ref for e in item.records if e.kind == "evidence"])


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
    return {"engine": ENGINE, "policy": policy_digest(project), "moment": moment, "snapshots": snapshots,
            "statements": store.last_change(affected.AUTHORED, ignoring=affected.EVALUATION),
            "sources": {s.id: {k: v for k, v in plain(source_record(project, s)).items() if k not in ("id", "rev", "project")} for s in project.sources},
            "rules": [rule_wire(x) for x in project.rules], **({"max_age_days": project.max_age_days} if project.max_age_days else {})}


def evaluate(store: Store, project: Project, moment: str, *, actor: str, reuse: bool = False, only: Mapping[str, Any] | None = None,
             operation: str = "audit", describe: Callable[[Assessment], dict[str, Any] | None] | None = None,
             confirmed: Iterable[tuple[str, str]] = (), noted: Mapping[str, Any] | None = None) -> r.Run:
    """Assess occurrences in durable batches. Repeating an interrupted run continues behind the last batch.

    `describe` turns an assessment into a report row before it is written. Rows are saved with their batch.
    `noted` is kept with the finished run, so that the next one can tell what is new.
    """
    idents = sorted(only) if only is not None else store.ids("occurrence")
    with store.change("sources", actor=actor, reason="Configured sources") as change:
        for source in project.sources:
            change.save(source_record(project, source))
    basis = inputs(store, project, moment)
    run = store.start_run(operation, digest([basis, operation, reuse, idents if only is not None else None]), owner=actor)
    saved = store.run(run.id).stats or {}
    rows, total = list(plain(saved.get("rows", ()))), saved.get("assessed", 0)
    run.advance(run.cursor, {**basis, "assessed": total, "rows": rows})
    worker, pending = assessor(store, project, moment, reuse=reuse), waiting(store)
    worker.confirmed = frozenset(confirmed)
    for start in range(run.cursor, len(idents), BATCH):
        if cancelled():
            raise Cancelled(f"stopped after {run.cursor} of {len(idents)} statements, repeat the command to continue")
        batch = idents[start:start + BATCH]
        items = [a for ident in batch for a in worker.assess(ident)]
        if describe is not None:
            rows += [row for item in items if (row := describe(item)) is not None]
        total += len(items)
        with store.change(operation, actor=actor, reason=f"Evaluated at {moment}") as change:
            write(store, change, items, run.id, start + 1, pending)
            run.advance(start + len(batch), {**basis, "assessed": total, "rows": rows})
    # The inputs are kept with the result, so a later run can tell which of them changed.
    run.finish("completed", {**basis, "assessed": total, "rows": rows, "places": len(idents), **(noted or {})})
    return store.run(run.id)


def ensure(store: Store, project: Project, moment: str, *, actor: str) -> None:
    """Evaluate unless a completed run already used exactly these inputs."""
    if evaluated(store) != inputs(store, project, moment):
        told = surface.reported(store)
        evaluate(store, project, moment, actor=actor, noted=None if told is None else {surface.GAP: told})


INPUTS = ("engine", "policy", "moment", "snapshots", "statements", "sources", "rules", "max_age_days")


def evaluated(store: Store) -> dict[str, Any] | None:
    """Inputs of the newest completed evaluation of the whole workspace."""
    for run in reversed(store.runs()):
        if run.status == "completed" and run.operation in ("audit", "watch"):
            return {k: plain(run.stats[k]) for k in INPUTS if k in run.stats}
    return None


def anchor(store: Store, project: Project, *, actor: str) -> list[str]:
    """Read imported evidence at the revision that the earlier audit used, before anything newer is compared with it."""
    waiting_for: dict[tuple[tuple[str, str], ...], list[str]] = {}
    for decision in store.heads("decision"):
        ident = r.split_ref(decision.occurrence)[0]
        if decision.basis == "imported" and decision.method == "import" and store.find(decision_id(ident, decision.question)) is None:
            wanted = (decision.extra or {}).get("revisions") or {}
            waiting_for.setdefault(tuple(sorted(wanted.items())), []).append(ident)
    configured = {r.named_id("source", s.id): s for s in project.sources if s.kind == "git"}
    notes = []
    for revisions, idents in sorted(waiting_for.items()):
        chosen = [replace(configured[name], revision=revision) for name, revision in revisions if name in configured]
        if not chosen:
            continue
        failed = {x["source"]: x["gaps"][0]["detail"] for x in take(store, project, chosen, actor=actor) if x["snapshot"] is None}
        notes += [f"{name}: {detail}" for name, detail in failed.items()]
        read = [(r.named_id("source", s.id), s.revision) for s in chosen if s.id not in failed]
        evaluate(store, project, utc_text(project.as_of), actor=actor, only=dict.fromkeys(idents), operation="anchor", confirmed=read)
    return notes


def standing(store: Store) -> dict[str, Any]:
    """Totals of the current state, computed from the records alone."""
    verdicts: Counter[str] = Counter()
    basis: Counter[str] = Counter()
    decided = set()
    current = decisions(store)
    for decision in current:
        decided.add(r.split_ref(decision.occurrence)[0])
        verdicts[decision.verdict] += 1
        basis[decision.basis] += 1
    needless = exemption(store, (evaluated(store) or {}).get("moment"))
    places: Counter[str] = Counter()
    linked: Counter[str] = Counter()
    for occurrence in store.heads("occurrence"):
        if occurrence.state != "removed":
            places[occurrence.status] += 1
            linked["decided" if occurrence.id in decided else needless(occurrence) or "unlinked"] += 1
    findings = Counter(f.status for f in store.heads("finding"))
    severity = Counter(f.severity for f in store.heads("finding") if f.status not in CLOSED)
    owners = Counter(f.owner for f in store.heads("finding") if f.status not in CLOSED)
    evidence = Counter(e.status for e in proofs(store))
    packets = [p for p in store.heads("packet") if p.status in ("open", "claimed")]
    unclassified = sum(o.state != "removed" and o.id not in decided for i in store.lookup("disposition", "unclassified", kind="claim") for o in store.referrers(i, kind="occurrence", role="claim"))
    undecided = sum(d.method == "unjudged" for d in current)
    sort = lambda c: dict(sorted(c.items()))  # noqa: E731
    pairs = Counter(c.relation for c in comparing.work(store))
    shown = surface.recorded(store)
    return {"verdicts": sort(verdicts), "comparisons": sort(pairs), "basis": sort(basis), "occurrences": sort(places), "unlinked": linked["unlinked"], "set_aside": linked["set aside"],
            "findings": sort(findings), "severity": sort(severity), "owners": sort(owners), "evidence": sort(evidence), "review": len(packets),
            "undecided": undecided, "unclassified": unclassified, "duties": duties(store, decided),
            "undocumented": sum(len((c.extra or {}).get(surface.GAP, ())) for c in shown), "unread": sum(bool(c.inaccessible) for c in shown)}


def duties(store: Store, decided: set[str]) -> int:
    """What a policy demands and nobody compared with the product. Many duties bind people, so this alone is no gap."""
    ruling = {s.id for s in store.heads("source") if s.role == "obligation"}
    return sum(o.source in ruling and o.state == "current" and o.id not in decided and (c := store.get(o.claim)).disposition == "checkable" and c.modality in ("must", "must_not")
               for o in store.heads("occurrence")) if ruling else 0


def exemption(store: Store, moment: str | None) -> Callable[[r.Occurrence], str]:
    """Why a statement needs no evidence, or an empty text."""
    quiet = {i for kind in ("narrative", "example") for i in store.lookup("disposition", kind, kind="claim")}
    ruling = {s.id for s in store.heads("source") if s.role == "obligation"}  # What a policy demands is evidence for others.

    def why(occurrence: r.Occurrence) -> str:
        if r.split_ref(occurrence.claim)[0] in quiet:
            return "asserts nothing"
        if occurrence.source in ruling:
            return "governs"
        return "set aside" if occurrence.state in ("archived", "draft") or occurrence.ended and moment and occurrence.ended <= moment else ""  # Nobody is told this now.
    return why


def incomplete(state: dict[str, Any]) -> bool:
    """True while something required is unknown, unresolved or waiting for a reviewer."""
    return bool(state["verdicts"].get("insufficient") or state["verdicts"].get("partial") or state["unlinked"] or state["review"] or state["comparisons"] or state["undocumented"] or state["unread"]
                or any(n for k, n in state["occurrences"].items() if k != "resolved")
                or any(n for k, n in state["evidence"].items() if k not in ("resolved", "moved")))


def summary_line(state: dict[str, Any]) -> str:
    verdicts = {k: n - (state["undecided"] if k == "insufficient" else 0) for k, n in state["verdicts"].items()}
    parts = [f"{n} {k}" for k, n in verdicts.items() if n > 0] + ([f"{state['unlinked']} without evidence"] if state["unlinked"] else [])
    return ", ".join([*parts, f"{state['review'] + state['undecided']} waiting for a person", count(open_findings(state), "open finding"),
                      *([count(sum(state["comparisons"].values()), "point") + " to review in documents"] if state["comparisons"] else []),
                      *([count(state["undocumented"], "public name") + " in no document"] if state["undocumented"] else [])])


def open_findings(state: dict[str, Any]) -> int:
    return sum(n for k, n in state["findings"].items() if k not in CLOSED)


def audit(config: Path, *, as_of: str | None = None, capture: bool = True, state_dir: Path | None = None, actor: str = "operator",
          clock: Clock = system_clock) -> Outcome:
    project = load_project(config, state_dir=state_dir)
    moment = moment_of(project, as_of, clock)
    with open_store(project, readonly=False, clock=clock) as store:
        notes = anchor(store, project, actor=actor) if capture else []
        reports = take(store, project, project.sources, actor=actor) if capture else []
        read = extracting.refresh(store, project, extracting.extracted(store), actor=actor)
        links = linking.refresh(store, project, actor=actor)
        public = surface.refresh(store, project, actor=actor)
        pairs = comparing.follow(store, project, moment, actor=actor)
        run = evaluate(store, project, moment, actor=actor, noted={surface.GAP: surface.gaps(store)}).id
        state = standing(store)
    gaps = [{"source": x["source"], **g} for x in reports for g in x["gaps"]] + read.gaps + links.notes + pairs.notes + (public.notes if public else [])
    partial = incomplete(state) or completeness(reports) != "complete"
    opened = open_findings(state)
    lines = [f"Evaluated at {moment}", *table([*state["verdicts"].items(), ("open findings", opened), ("not linked", state["unlinked"]),
                                               ("waiting for a person", state["review"] + state["undecided"]),
                                               *((f"{relation} in documents", n) for relation, n in state["comparisons"].items()),
                                               *([("public names in no document", state["undocumented"])] if state["undocumented"] else []),
                                               *([("duties not compared with the product", state["duties"])] if state["duties"] else [])])]
    lines += [f"The earlier audit cannot be confirmed. {x}" for x in notes]
    if links.new:
        lines.append(f"Linked {count(links.new, 'statement')} to command lines in the code")
    if state["undocumented"]:
        lines.append("Use kazproof inventory to see the public names that no document describes")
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
            lines.append(f"{title(store, occurrence.id)}  {occurrence.language}  {occurrence.status}")
            for item in items:
                place["questions"].append(_question(store, item))
                if item.decision is None:
                    continue
                lines.append(f"  {item.question}: {item.decision.verdict}{'' if item.state == 'fresh' else f' ({item.state})'}  {item.decision.reason}")
                lines += [f"    changed: {x}" for x in item.reasons]
                for ref in item.decision.evidence:
                    evidence = next((e for e in item.records if e.kind == "evidence" and e.ref == ref), None) or store.get(ref)
                    lines.append(f"    {title(store, evidence.selector)}  {evidence.locator.label() if evidence.locator else evidence.status}"
                                 f"  {' '.join(evidence.excerpt.split())[:160]}")
                lines += [f"    set aside: {why}" for why in dict.fromkeys(why for _, why in (item.ruling.set_aside if item.ruling else ()))]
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
