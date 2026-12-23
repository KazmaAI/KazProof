"""Decisions by people. They rest on the evidence that is current at that moment and nothing else."""
from __future__ import annotations

from dataclasses import replace
from pathlib import Path
from typing import Any

from ..domain import records as r
from ..domain.errors import Conflict, InvalidInput
from ..domain.wire import utc_text
from ..evidence.assess import Assessment, decision_id
from ..evidence.links import DERIVED, PAIRED, decisions, linked
from ..evidence.resolve import resolve
from ..project import load_project
from ..storage.store import Clock, Store, system_clock
from . import comparing
from .auditing import assessor, evaluated, inputs, moment_of, waiting
from .capture import current_view
from .findings import beside, findings_for
from .outcome import Outcome, count
from .tracing import title
from .workspace import open_store


KINDS = ("recheck", "undecided", "comparison", "uncertain", "unclassified")
SHOWN = 20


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
                rows.append({"kind": "recheck", "packet": packet.id, "occurrence": occurrence.id, "claim": r.split_ref(occurrence.claim)[0], "place": title(store, occurrence.id),
                             "text": store.get(occurrence.claim).text, "question": decision.question if decision else None,
                             "earlier": decision.verdict if decision else None, "decided_by": decision.actor if decision else None, "reason": packet.reason})
        seen = {(x["occurrence"], x["question"]) for x in rows}
        current = decisions(store)
        for decision in current:  # Never decided, because no rule applies to prose.
            occurrence = store.get(r.split_ref(decision.occurrence)[0])
            unsure = occurrence.method in PAIRED and decision.verdict == "insufficient" and decision.method != "review"  # A version or page that no rule could compare completely.
            if (unsure or decision.method == "unjudged") and (occurrence.id, decision.question) not in seen:
                rows.append({"kind": "uncertain" if unsure else "undecided", "packet": None, "occurrence": occurrence.id, "claim": r.split_ref(occurrence.claim)[0], "place": title(store, occurrence.id),
                             "text": store.get(occurrence.claim).text, "question": decision.question, "earlier": None, "decided_by": None,
                             "reason": decision.reason})
        decided = {r.split_ref(d.occurrence)[0] for d in current}
        for claim in map(store.get, store.lookup("disposition", "unclassified", kind="claim")):
            for occurrence in store.referrers(claim.id, kind="occurrence", role="claim"):
                if occurrence.state != "removed" and occurrence.id not in decided:
                    rows.append({"kind": "unclassified", "packet": None, "occurrence": occurrence.id, "claim": claim.id, "place": title(store, occurrence.id), "text": claim.text,
                                 "question": None, "earlier": None, "decided_by": None, "reason": (claim.extra or {}).get("why") or "Nobody classified the statement."})
        pairs = [comparing.row(store, c) for c in comparing.work(store)]
        for pair in pairs:
            side = pair["other"] or pair["governing"]
            rows.append({"kind": "comparison", "packet": None, "occurrence": side["occurrence"], "claim": side["claim"], "place": comparing.at(side), "text": side["text"],
                         "question": pair["question"], "earlier": None, "decided_by": None, "reason": pair["reason"], "comparison": pair})
    rows.sort(key=lambda x: (KINDS.index(x["kind"]), x["place"], x["question"] or ""))
    kinds = {k: [x for x in rows if x["kind"] == k] for k in KINDS}
    lines = [f"{count(len(kinds['recheck']) + len(kinds['undecided']), 'statement')} waiting for a person"]
    hidden = 0
    if pairs:
        lines[0] += f", {count(len(pairs), 'point')} in documents"
    if kinds["uncertain"]:
        lines[0] += f", {count(len(kinds['uncertain']), 'page')} not compared completely"
    if kinds["unclassified"]:
        lines[0] += f", {len(kinds['unclassified'])} not classified"
    for row in kinds["recheck"] + kinds["undecided"]:
        lines += [f"{row['text'][:160]}", f"  {row['place']}  {row['question']}  {row['claim']}",
                  f"  {'was ' + row['earlier'] + ' by ' + row['decided_by'] + '. ' if row['earlier'] else ''}{row['reason'][:300]}"]
    if pairs:
        listed, hidden = comparing.grouped(pairs)
        lines += ["", "In documents. Use kazproof review accept or dismiss", *(f"  {x}" for x in listed)]
        if hidden:
            lines.append(f"  {hidden} more groups in --json")
    if kinds["uncertain"]:
        lines += ["", "Not compared completely. Use kazproof review decide"]
        for row in kinds["uncertain"][:SHOWN]:
            lines += [f"  {row['occurrence']}  {row['text'][:160]}", f"    {row['reason'][:300]}"]
        if len(kinds["uncertain"]) > SHOWN:
            lines.append(f"  {len(kinds['uncertain']) - SHOWN} more in --json")
    if kinds["unclassified"]:
        lines += ["", "Not classified. Use kazproof review classify"]
        lines += [f"  {x['claim']}  {x['place']}  {x['text'][:100]}" for x in kinds["unclassified"][:SHOWN]]
        if len(kinds["unclassified"]) > SHOWN:
            lines.append(f"  {len(kinds['unclassified']) - SHOWN} more in --json")
    return Outcome("review list", {"items": rows}, lines, suppressed=hidden + sum(max(0, len(kinds[k]) - SHOWN) for k in ("uncertain", "unclassified")))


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
            raise Conflict("the statement is no longer in its document, confirm that with kazproof review remove")
        decisions = [_decided(store, a, verdict, reason.strip(), actor, now) for a in items]
        with store.change("review", actor=actor, reason=reason.strip()) as change:
            for item, decision in zip(items, decisions):
                for record in item.records:
                    if record.kind != "decision":
                        change.save(record)
                change.put(decision)
                for finding in findings_for(store, [replace(item, decision=decision, state="revised"), *beside(store, item)]):
                    change.save(finding)
                for packet in pending.get(item.occurrence.id, ()):
                    if any(i.startswith(decision.id) for i in packet.items):
                        change.save(replace(packet, status="answered", assignee=actor))
        rows: list[dict[str, Any]] = [r.to_wire(d) for d in decisions]
    lines = [f"{d.verdict}  {d.question}  {d.occurrence}" for d in decisions]
    lines += [f"  A rule would have decided {d.extra['rule']}" for d in decisions if d.extra]
    return Outcome("review decide", {"decisions": rows}, lines)


def classify(config: Path, idents: list[str], *, disposition: str, reason: str, actor: str, state_dir: Path | None = None, clock: Clock = system_clock) -> Outcome:
    """Say what a statement is. Reading the page again keeps the answer as long as its text stays the same."""
    project = load_project(config, state_dir=state_dir)
    if not reason.strip():
        raise InvalidInput("a classification needs a reason")
    with open_store(project, readonly=False, clock=clock) as store:
        claims = {}
        for ident in idents:
            record = store.get(ident)
            record = store.get(r.split_ref(record.claim)[0]) if record.kind == "occurrence" else record
            if record.kind != "claim":
                raise InvalidInput(f"name a claim or occurrence, {ident} is a {record.kind}")
            _own(store, record)
            claims[record.id] = record
        decided = [c.id for c in claims.values() if disposition in ("narrative", "example") and linked(store, c.id)]
        if decided:
            raise Conflict(f"{decided[0]} has evidence and decisions, it cannot become {disposition}")
        with store.change("classify", actor=actor, reason=reason.strip()) as change:
            for claim in claims.values():
                extra = {**(claim.extra or {}), "classified_by": actor, "classified_as": reason.strip()}
                saved = change.save(replace(claim, disposition=disposition, extra=extra))
                for occurrence in store.referrers(claim.id, kind="occurrence", role="claim"):
                    change.save(replace(occurrence, claim=saved.ref))
    return Outcome("review classify", {"claims": sorted(claims), "disposition": disposition}, [f"{disposition}  {c.text[:160]}" for c in claims.values()])


def _claim(store: Store, ident: str) -> r.Claim:
    record = store.get(ident)
    if record.kind == "occurrence":
        record = store.get(r.split_ref(record.claim)[0])
    if record.kind != "claim":
        raise InvalidInput(f"name a claim or occurrence, {ident} is a {record.kind}")
    _own(store, record)
    return record


def _own(store: Store, claim: r.Claim) -> None:
    if any(o.method in PAIRED for o in store.referrers(claim.id, kind="occurrence", role="claim")):
        raise Conflict(f"{claim.id} compares two whole pages and has no other evidence. Describe a deliberate difference with [[sites.omissions]] or [[translations.exceptions]] in the project file")


def link(config: Path, ident: str, *, source: str, path: str | None = None, key: str | None = None, lines: tuple[int, ...] = (), quote: str | None = None, option: str | None = None,
         symbol: str | None = None, run: str | None = None, question: str = "behavior", context: bool = False, reason: str, actor: str, state_dir: Path | None = None, clock: Clock = system_clock) -> Outcome:
    """Say which evidence answers a question about a statement. It replaces links that kazproof found itself."""
    project = load_project(config, state_dir=state_dir)
    if not reason.strip():
        raise InvalidInput("a link needs a reason")
    if source not in {s.id for s in project.sources}:
        raise InvalidInput(f"unknown source {source}, configured sources are {', '.join(s.id for s in project.sources)}")
    name = r.named_id("source", source)
    with open_store(project, readonly=False, clock=clock) as store:
        claim = _claim(store, ident)
        view = current_view(store, name)
        if view is None:
            raise Conflict(f"nothing was captured from {source}, run kazproof snapshot first")
        if option:
            found = view.interface().describe(option)
            if found.place is None or (found.observed or {}).get("absent"):
                raise Conflict(f"{source}: {found.detail or f'{option} is not defined there'}")
            path, key = found.place.path, option
        elif path is None:
            raise InvalidInput("name the evidence with --path or --option")
        form = "interface" if option else "key" if key else "symbol" if symbol else "receipt" if run else "lines" if lines else "quote" if quote else "file"
        key = key or symbol or run
        selector = r.Selector(id=r.make_id("selector", "reviewed", name, form, path, key, list(lines), quote), rev=1, project=store.project, source=name, form=form, path=path, key=key,
                              lines=lines, quote=quote)
        result = resolve(selector, view)
        if not result.found:
            raise Conflict(f"{source}/{path}: {result.detail or result.status}")
        binding = r.Binding(id=r.make_id("binding", claim.id, selector.id, question), rev=1, project=store.project, claim=claim.id, selector=selector.id, question=question,
                            role="context" if context else "decisive")
        with store.change("evidence", actor=actor, reason=reason.strip()) as change:
            if store.find(selector.id) is None:
                change.save(selector)
            change.save(binding)
            if not context:
                for other in linked(store, claim.id, question):
                    if other.method == DERIVED:
                        change.save(replace(other, role="none"))
            if claim.disposition in ("unclassified", "example"):  # It is worth checking now.
                saved = change.save(replace(claim, disposition="checkable"))
                for occurrence in store.referrers(claim.id, kind="occurrence", role="claim"):
                    change.save(replace(occurrence, claim=saved.ref))
        place = f"{path}{f':{result.locator.start_line}' if result.locator and result.locator.start_line else ''}{f' {key}' if key else ''}"
    return Outcome("review link", {"claim": claim.id, "selector": selector.id, "question": question, "place": f"{source}/{place}"},
                   [f"linked  {claim.text[:160]}", f"  {question}: {source}/{place}", "The next audit or watch decides with it."])


def unlink(config: Path, ident: str, *, question: str | None = None, selector: str | None = None, reason: str, actor: str, state_dir: Path | None = None,
           clock: Clock = system_clock) -> Outcome:
    """Say that evidence does not answer the question. The same link is not made again."""
    project = load_project(config, state_dir=state_dir)
    if not reason.strip():
        raise InvalidInput("removing a link needs a reason")
    with open_store(project, readonly=False, clock=clock) as store:
        claim = _claim(store, ident)
        found = [b for b in linked(store, claim.id, question) if selector in (None, b.selector)]
        if not found:
            raise Conflict(f"{claim.id} has no such link")
        with store.change("evidence", actor=actor, reason=reason.strip()) as change:
            for binding in found:
                change.save(replace(binding, role="none", method=None, agreed=None))
        rows = [{"selector": b.selector, "question": b.question} for b in found]
    return Outcome("review unlink", {"claim": claim.id, "removed": rows}, [f"unlinked  {claim.text[:160]}", *(f"  {x['question']}: {x['selector']}" for x in rows)])


def remove(config: Path, idents: list[str], *, reason: str, actor: str, state_dir: Path | None = None, clock: Clock = system_clock) -> Outcome:
    """Confirm that a lost statement was removed on purpose. Its history stays."""
    project = load_project(config, state_dir=state_dir)
    if not reason.strip():
        raise InvalidInput("a removal needs a reason")
    with open_store(project, readonly=False, clock=clock) as store:
        found = [store.get(i) for ident in idents for i in places(store, ident)[0]]
        lost = [o for o in found if o.status == "missing"]
        if not lost:
            raise Conflict("the statement is still in its document. Only one that kazproof watch could not find any more can be removed")
        pending, gone = waiting(store), {o.id for o in lost}
        with store.change("remove", actor=actor, reason=reason.strip()) as change:
            for occurrence in lost:
                change.save(replace(occurrence, state="removed"))
                for packet in pending.get(occurrence.id, ()):
                    change.save(replace(packet, status="answered", assignee=actor))
            for finding in store.heads("finding"):
                open_ = finding.status not in ("closed", "withdrawn", "accepted", "awaiting_verification")
                if open_ and all(r.split_ref(store.get(d).occurrence)[0] in gone for d in finding.decisions):
                    change.save(replace(finding, status="awaiting_verification", reason=f"The statement was removed. {reason.strip()}"))
        rows = [{"occurrence": o.id, "place": title(store, o.id)} for o in lost]
    return Outcome("review remove", {"removed": rows}, [f"removed  {x['place']}" for x in rows])
