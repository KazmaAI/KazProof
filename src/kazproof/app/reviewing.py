"""Decisions by people. They rest on the evidence that is current at that moment and nothing else."""
from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

from ..compare.values import open_bound
from ..domain import records as r
from ..domain.errors import Conflict, InvalidInput
from ..domain.people import person, same_person
from ..domain.wire import is_time, plain, utc_text
from ..evidence.assess import Assessment, Assessor, decision_id
from ..evidence import judged
from ..evidence.links import DERIVED, PAIRED, decisions, linked, unclassified
from ..evidence.points import ANSWERS, granted, key, points_of, said_of
from ..evidence.resolve import Resolution, resolve
from ..evidence.stated import Glossary, read_page
from ..extract.text import squash
from ..project import Project, load_project
from ..review import causes
from ..storage.store import Change, Clock, Store, system_clock
from . import comparing, present, suggesting
from .auditing import assessor, evaluated, inputs, keep, moment_of, waiting
from .capture import current_view
from .findings import beside, decided, findings_for
from .grouping import editors, fixes, settle
from .meanwhile import untouched
from .outcome import Outcome, count
from .reader import quick
from .tracing import title
from .workspace import open_store


KINDS = ("recheck", "undecided", "comparison", "uncertain", "unclassified")
SHOWN = 20
OPEN = "  {key} can be any value by its name. If it is the most or the least that is allowed, link it again with --limit maximum or --limit minimum"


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


def suggested(about: Iterable[r.Proposal]) -> list[dict[str, Any]]:
    return [{"id": p.id, "provider": p.provider, "model": p.model, "simulated": p.simulated, "answer": p.answer, "reason": p.reason, "against": list(p.against)} for p in about]


@dataclass
class Question:
    """One thing that waits for a person. What it says is only put together for whoever shows it, because two documents can differ in many thousands of places."""

    kind: str
    occurrence: str
    question: str | None
    place: str
    packet: str | None
    relation: str  # of a comparison
    comparison: str
    make: Callable[[Any], dict[str, Any]]  # from the workspace
    governing: str | None = None  # the statement that decides, in a comparison
    urgent: int = 0
    disputed: bool = False
    suggestions: list[dict[str, Any]] = field(default_factory=list)

    @property
    def stage(self) -> str:
        """One of `upcoming.STAGES`."""
        return comparing.stage(self.relation) if self.kind == "comparison" else "question"

    def row(self, store: Any) -> dict[str, Any]:
        return {**self.make(store), "suggestions": self.suggestions, "disputed": self.disputed}


def waiting_rows(store: Store, worker: Callable[[], Assessor], judge: bool) -> list[dict[str, Any]]:
    """Everything that waits for a person, in the order in which it is shown."""
    store = quick(store)
    return [x.row(store) for x in questions(store, worker, judge)]


def _pair(store: Store, item: r.Comparison) -> dict[str, Any]:
    pair = comparing.row(store, item)
    side = pair["other"] or pair["governing"]
    return {"kind": "comparison", "packet": None, "occurrence": side["occurrence"], "claim": side["claim"], "place": comparing.at(side), "text": side["text"],
            "question": pair["question"], "earlier": None, "decided_by": None, "reason": pair["reason"], "comparison": pair}


def row_of(store: Any, ident: str) -> dict[str, Any]:
    """The row of one comparison, as in `waiting_rows`."""
    return {**_pair(store, store.get(ident)), "suggestions": [], "disputed": False}


def questions(store: Store, worker: Callable[[], Assessor], judge: bool) -> list[Question]:
    """The same with only what is needed to count and to sort it. `worker` is only needed if models suggested something. With the `judge` on, its own verdicts wait for the judge if they do not hold any more."""
    store, rows = quick(store), []
    for packets in waiting(store).values():
        for packet in packets:
            if judged.asks(store, packet, judge):
                continue
            items = dict.fromkeys(packet.items)
            occurrence = store.get(next(r.split_ref(i)[0] for i in items if i.startswith("occ:")))
            decision = next((store.get(i) for i in items if i.startswith("decision:")), None)
            rows.append({"kind": "recheck", "packet": packet.id, "occurrence": occurrence.id, "claim": r.split_ref(occurrence.claim)[0], "place": title(store, occurrence.id),
                         "text": store.get(occurrence.claim).text, "question": decision.question if decision else None,
                         "earlier": decision.verdict if decision else None, "decided_by": decision.actor if decision else None, "reason": packet.reason})
    seen = {(x["occurrence"], x["question"]) for x in rows}
    current = decisions(store)
    for decision in current:  # Never decided, because no rule applies to prose.
        if decision.method != "unjudged" and (decision.verdict != "insufficient" or decision.method in judged.SPOKEN):
            continue
        occurrence = store.get(r.split_ref(decision.occurrence)[0])
        unsure = occurrence.method in PAIRED and decision.verdict == "insufficient"  # A version or page that no rule could compare completely.
        if (unsure or decision.method == "unjudged") and (occurrence.id, decision.question) not in seen:
            rows.append({"kind": "uncertain" if unsure else "undecided", "packet": None, "occurrence": occurrence.id, "claim": r.split_ref(occurrence.claim)[0], "place": title(store, occurrence.id),
                         "text": store.get(occurrence.claim).text, "question": decision.question, "earlier": None, "decided_by": None,
                         "reason": decision.reason})
    decided = {r.split_ref(d.occurrence)[0] for d in current}
    for ident, place in unclassified(store, decided):
        claim = store.get(ident)
        rows.append({"kind": "unclassified", "packet": None, "occurrence": place, "claim": ident, "place": title(store, place), "text": claim.text,
                     "question": None, "earlier": None, "decided_by": None, "reason": (claim.extra or {}).get("why") or "Nobody classified the statement."})
    found = [Question(x["kind"], x["occurrence"], x["question"], x["place"], x["packet"], "", "", lambda store, x=x: x) for x in rows]
    known = store.memory("questions")
    for ident in store.ids("comparison", status="open", relation=comparing.WORK):
        if ident not in known:
            pair = store.get(ident)
            side = pair.other or pair.governing
            known[ident] = (side,), Question("comparison", side, pair.question, comparing.spot(store, side), None, pair.relation, ident, lambda store, ident=ident: _pair(store, store.get(ident)), pair.governing, comparing.urgency(pair.relation, pair.differences))
        found.append(known[ident][1])
    said = suggesting.by_place(suggesting.live(store, worker())) if store.count("proposal") else {}
    for item in found if said else ():
        if item.kind != "comparison" and (about := said.get((item.occurrence, item.question))):
            item.suggestions, item.disputed = suggested(about), suggesting.disputed(about)
    found.sort(key=lambda x: (KINDS.index(x.kind), not x.disputed, x.urgent, x.place, x.question or ""))
    return found


def queue(config: Path, *, state_dir: Path | None = None, clock: Clock = system_clock) -> Outcome:
    project = load_project(config, state_dir=state_dir)
    with open_store(project) as store:
        rows = waiting_rows(store, lambda: assessor(store, project, moment_of(project, None, clock)), project.judge)
    kinds = {k: [x for x in rows if x["kind"] == k] for k in KINDS}
    lines = [f"{count(len(kinds['recheck']) + len(kinds['undecided']), 'statement')} waiting for a person"]
    hidden = 0
    if pairs := [x["comparison"] for x in kinds["comparison"]]:
        lines[0] += f", {count(len(pairs), 'point')} in documents"
    if kinds["uncertain"]:
        lines[0] += f", {count(len(kinds['uncertain']), 'page')} not compared completely"
    if kinds["unclassified"]:
        lines[0] += f", {len(kinds['unclassified'])} not classified"
    if disputed := sum(x["disputed"] for x in rows):
        lines[0] += f". {count(disputed, 'suggestion')} of a model {'is' if disputed == 1 else 'are'} disputed, look there first"
    for row in kinds["recheck"] + kinds["undecided"]:
        lines += [f"{row['text'][:160]}", f"  {row['place']}  {row['question']}  {row['claim']}",
                  f"  {'was ' + row['earlier'] + ' by ' + row['decided_by'] + '. ' if row['earlier'] else ''}{row['reason'][:300]}", *_suggested(row)]
    if pairs:
        listed, hidden = comparing.grouped(pairs)
        lines += ["", "In documents. Use kazproof review accept or dismiss", *(f"  {x}" for x in listed)]
        if hidden:
            lines.append(f"  {hidden} more groups in --json. After an audit, kazproof next hands out one after the other and kazproof inbox lists all of them")
    if kinds["uncertain"]:
        lines += ["", "Not compared completely. Use kazproof review decide"]
        for row in kinds["uncertain"][:SHOWN]:
            lines += [f"  {row['occurrence']}  {row['text'][:160]}", f"    {row['reason'][:300]}"]
        if len(kinds["uncertain"]) > SHOWN:
            lines.append(f"  {len(kinds['uncertain']) - SHOWN} more in --json")
    if kinds["unclassified"]:
        lines += ["", "Not classified. Use kazproof review classify"]
        lines += [y for x in kinds["unclassified"][:SHOWN] for y in (f"  {x['claim']}  {x['place']}  {x['text'][:100]}", *_suggested(x))]
        if len(kinds["unclassified"]) > SHOWN:
            lines.append(f"  {len(kinds['unclassified']) - SHOWN} more in --json")
    return Outcome("review list", {"items": rows}, lines, suppressed=hidden + sum(max(0, len(kinds[k]) - SHOWN) for k in ("uncertain", "unclassified")))


def _suggested(row: dict[str, Any]) -> list[str]:
    lines = []
    for item in row["suggestions"]:
        lines.append(f"    {item['provider']} suggests {item['answer']}: {item['reason'][:200]}" if item["answer"] else f"    {item['provider']}: {item['reason'][:200]}")
        lines += [f"      Against it: {x[:200]}" for x in item["against"]]
    if row["disputed"] and not any(x["against"] for x in row["suggestions"]):
        lines.append("      The models do not agree.")
    return lines


def answered(store: Store, item: Assessment, verdict: str, reason: str, actor: str, now: str, proposal: r.Proposal | None = None) -> r.Decision:
    ident = decision_id(item.occurrence.id, item.question)
    prior = store.find(ident)
    evidence = tuple(e.ref for e in item.records if e.kind == "evidence")
    found = [e for e in item.records if e.kind == "evidence" and e.status in ("resolved", "moved")]
    if verdict in ("supported", "contradicted") and not found:
        raise Conflict(f"{item.occurrence.id} has no evidence that can be read now, add some with kazproof claims or decide insufficient")
    parts = prior.breakdown if verdict == "partial" and prior is not None else ()
    if verdict == "partial" and not parts:
        raise Conflict(f"{item.occurrence.id} has no answer with parts that somebody could confirm. Say supported, contradicted or insufficient")
    rule = item.ruling.verdict if item.ruling and item.claim.predicate else None
    superseded = item.decision.supersedes if item.decision else None
    extra = {**({"rule": rule} if rule and rule != verdict else {}), **({"suggested": proposal.ref, "model": proposal.served_as, "simulated": proposal.simulated} if proposal else {}), **({ANSWERS: said} if (said := said_of(prior)) else {})}
    return r.Decision(id=ident, rev=prior.rev + 1 if prior else 1, project=store.project, occurrence=item.occurrence.ref, question=item.question,
                      verdict=verdict, reason=reason, method="review", actor=actor, role="reviewer", decided_at=now, evidence=evidence, basis="reviewed", breakdown=parts,
                      supersedes=superseded, dependency_key=item.read, expires_at=item.ruling.expires_at if item.ruling else None,
                      decision_owner=item.ruling.owner if item.ruling else None, extra=extra or None)


SINGLE = ("supported", "contradicted", "insufficient", "conflict")  # what somebody can say about one difference of two pages


def about(found: r.Finding) -> dict[str, list[str]]:
    """The differences of two pages that a finding is about, by their decision."""
    return {k: list(v) for k, v in ((found.extra or {}).get("members") or {}).items()}


def pointed(store: Store, worker: Assessor, item: Assessment, keys: Iterable[str], verdict: str, reason: str, actor: str, now: str) -> tuple[Assessment, r.Decision]:
    """The decision after a person spoke of some differences of two pages. The pages differ until none is left."""
    name = decision_id(item.occurrence.id, item.question)
    prior = store.find(name)
    worker.said[name] = said = {**said_of(prior), **{k: {"verdict": verdict, "actor": actor, "reason": reason, "at": now} for k in keys}}
    again = next(a for a in worker.assess(item.occurrence.id) if a.question == item.question)
    decision = answered(store, again, "supported", reason, actor, now)
    if (left := again.ruling.verdict) != "supported" and (summed := judged.summed(store, again, prior, said, now)) is not None:
        return again, summed
    if left != "supported":  # What a rule still finds decides about the pages, and not the word of this person.
        decision = replace(decision, verdict=left, reason=again.ruling.reason, method="structured", actor="kazproof", role="rule", basis="verified", breakdown=again.ruling.breakdown, dependency_key=again.key)
    return again, replace(decision, extra={**{k: v for k, v in (plain(decision.extra) or {}).items() if k != "rule"}, ANSWERS: said})


def _differences(item: Assessment) -> list[Any]:
    """What rules found between two pages."""
    return next((points_of(e.observed) for e in item.records if e.kind == "evidence" and isinstance(e.observed, Mapping) and "points" in e.observed), []) if item.occurrence.method in PAIRED else []


def record(store: Store, items: list[Assessment], verdict: str, reason: str, actor: str, *, proposal: r.Proposal | None = None, given: list[r.Decision] | None = None) -> list[r.Decision]:
    """Write the decision of a person with everything that follows from it. `proposal` is the suggestion that this person took over, `given` what was decided about single differences."""
    pending, now, said = waiting(store), utc_text(store.clock()), suggesting.current(store)
    decisions = given if given is not None else [answered(store, a, verdict, reason, actor, now, proposal) for a in items]
    with store.change("review", actor=actor, reason=reason) as change:
        for item, decision in zip(items, decisions):
            for found in item.records:
                if found.kind != "decision":
                    change.save(found)
            change.put(decision)
            for finding in findings_for(store, [replace(item, decision=decision, state="revised"), *beside(store, item)]):
                keep(store, change, finding)
            if given is not None and decision.verdict != "supported":
                continue  # The pages still wait for an answer.
            for packet in pending.get(item.occurrence.id, ()):
                if any(i.startswith(decision.id) for i in packet.items):
                    change.save(replace(packet, status="answered", assignee=actor))
            for other in said.get((item.occurrence.id, item.question), ()):
                change.save(suggesting.settled(other, proposal, actor, verdict, reason))
    return decisions


def current(store: Store, project: Project, moment: str) -> None:
    """A decision rests on what the last evaluation saw."""
    if evaluated(store) != inputs(store, project, moment):
        raise Conflict("sources, statements or rules changed since the last evaluation, run kazproof watch first")


def there(items: Iterable[Assessment]) -> None:
    if any(a.state == "gone" for a in items):
        raise Conflict("the statement is no longer in its document, confirm that with kazproof review remove")


def decide(config: Path, ident: str, *, verdict: str, reason: str, question: str | None = None, as_of: str | None = None, seen: Iterable[str] = (), state_dir: Path | None = None,
           actor: str, clock: Clock = system_clock) -> Outcome:
    project = load_project(config, state_dir=state_dir)
    moment = moment_of(project, as_of, clock)
    if not reason.strip():
        raise InvalidInput("a decision needs a reason")
    with open_store(project, readonly=False, clock=clock) as store, untouched(store, seen):
        current(store, project, moment)
        worker, wanted = assessor(store, project, moment), store.get(ident)
        if wanted.kind == "finding" and about(wanted):
            return _single(store, worker, wanted, verdict, reason.strip(), actor)
        idents, named = _behind(store, wanted) if wanted.kind == "finding" else places(store, ident)
        question = question or named
        items = [a for i in idents for a in worker.assess(i) if a.question and question in (None, a.question)]
        if not items:
            raise InvalidInput(f"{ident} has no evidence for {question or 'any question'}")
        if len({a.question for a in items}) > 1:
            raise InvalidInput(f"name one --question, {ident} answers {', '.join(sorted({a.question for a in items}))}")
        there(items)
        decisions = record(store, items, verdict, reason.strip(), actor)
        rows: list[dict[str, Any]] = [r.to_wire(d) for d in decisions]
    lines = [f"{d.verdict}  {d.question}  {d.occurrence}" for d in decisions]
    lines += [f"  A rule would have decided {d.extra['rule']}" for d in decisions if d.extra and "rule" in d.extra]
    settled = sum(map(len, map(_differences, items))) if verdict == "supported" else 0
    lines += [f"  It answers {count(settled, 'difference')} of these pages at once. For a single one, name its finding"] if settled > 1 else []
    return Outcome("review decide", {"decisions": rows, **({"settles": settled} if settled else {})}, lines)


def _behind(store: Store, found: r.Finding) -> tuple[list[str], str | None]:
    """The statement of a finding, and the question that was asked about it."""
    answers = [store.get(d) for d in found.decisions]
    if len({a.question for a in answers}) > 1 or len(answers) > 1:
        raise InvalidInput(f"{found.id} rests on several answers, name one of {', '.join(a.id for a in answers)}")
    return [r.split_ref(answers[0].occurrence)[0]], answers[0].question


def _single(store: Store, worker: Assessor, found: r.Finding, verdict: str, reason: str, actor: str) -> Outcome:
    """Somebody speaks of one difference between two pages. Everything else that differs there stays as it is."""
    if verdict not in SINGLE:
        raise InvalidInput(f"{found.id} is one difference of two pages, say {', '.join(SINGLE[:-1])} or {SINGLE[-1]}")
    items = asked(store, worker, found)
    now = utc_text(store.clock())
    done = [pointed(store, worker, item, keys, verdict, reason, actor, now) for item, keys in items]
    decisions = record(store, [a for a, _ in done], verdict, reason, actor, given=[d for _, d in done])
    left = [sum(said_of(d).get(key(p)[:16], {}).get("verdict") != "supported" for p in _differences(a)) for (a, _), d in zip(done, decisions)]
    lines = [f"{verdict}  {found.title[:160]}", *(f"  {d.occurrence}: {_left(n)}" for d, n in zip(decisions, left))]
    return Outcome("review decide", {"decisions": [r.to_wire(d) for d in decisions], "finding": found.id, "left": sum(left)}, lines)


def _left(number: int) -> str:
    return f"{count(number, 'difference')} left" if number else "no difference left"


def asked(store: Store, worker: Assessor, found: r.Finding) -> list[tuple[Assessment, list[str]]]:
    """The pages of a finding as they are now, with the differences that it is about."""
    result = []
    for ident, keys in about(found).items():
        decision = store.get(ident)
        item = next((a for a in worker.assess(r.split_ref(decision.occurrence)[0]) if a.question == decision.question and a.ruling is not None), None)
        known = {key(p)[:16] for p in _differences(item)} if item else set()
        if known.isdisjoint(keys):
            raise Conflict(f"{found.id} is about a difference that these pages no longer have")
        result.append((item, [k for k in keys if k in known]))
    there(a for a, _ in result)
    return result


def sortable(store: Store, claim: r.Claim, disposition: str) -> None:
    if disposition in ("narrative", "example") and linked(store, claim.id):
        raise Conflict(f"{claim.id} has evidence and decisions, it cannot become {disposition}")


def sort(store: Store, claims: list[r.Claim], disposition: str, reason: str, actor: str, *, proposal: r.Proposal | None = None) -> None:
    """Write what a person says about the kind of these statements."""
    for claim in claims:
        sortable(store, claim, disposition)
    said = suggesting.current(store)
    with store.change("classify", actor=actor, reason=reason) as change:
        for claim in claims:
            extra = {**(claim.extra or {}), "classified_by": actor, "classified_as": reason, **({"suggested": proposal.ref} if proposal else {})}
            saved = change.save(replace(claim, disposition=disposition, extra=extra))
            for occurrence in store.referrers(claim.id, kind="occurrence", role="claim"):
                change.save(replace(occurrence, claim=saved.ref))
                for other in said.get((occurrence.id, None), ()):
                    change.save(suggesting.settled(other, proposal, actor, disposition, reason))


def classify(config: Path, idents: list[str], *, disposition: str, reason: str, actor: str, seen: Iterable[str] = (), state_dir: Path | None = None, clock: Clock = system_clock) -> Outcome:
    """Say what a statement is. Reading the page again keeps the answer as long as its text stays the same."""
    project = load_project(config, state_dir=state_dir)
    if not reason.strip():
        raise InvalidInput("a classification needs a reason")
    with open_store(project, readonly=False, clock=clock) as store, untouched(store, seen):
        claims = {}
        for ident in idents:
            record = store.get(ident)
            record = store.get(r.split_ref(record.claim)[0]) if record.kind == "occurrence" else record
            if record.kind != "claim":
                raise InvalidInput(f"name a claim or occurrence, {ident} is a {record.kind}")
            own(store, record)
            claims[record.id] = record
        sort(store, list(claims.values()), disposition, reason.strip(), actor)
    return Outcome("review classify", {"claims": sorted(claims), "disposition": disposition}, [f"{disposition}  {c.text[:160]}" for c in claims.values()])


def _claim(store: Store, ident: str) -> r.Claim:
    record = store.get(ident)
    if record.kind == "occurrence":
        record = store.get(r.split_ref(record.claim)[0])
    if record.kind != "claim":
        raise InvalidInput(f"name a claim or occurrence, {ident} is a {record.kind}")
    own(store, record)
    return record


def own(store: Store, claim: r.Claim) -> None:
    if any(o.method in PAIRED for o in store.referrers(claim.id, kind="occurrence", role="claim")):
        raise Conflict(f"{claim.id} compares two whole pages and has no other evidence. Describe a deliberate difference with [[sites.omissions]] or [[translations.exceptions]] in the project file")


def _statements(store: Store, idents: list[str]) -> list[r.Claim]:
    """The statements that these records are about. For a finding or a cause these are the ones that were found wrong."""
    found: dict[str, r.Claim] = {}
    for ident in idents:
        record = store.get(ident)
        if record.kind in ("finding", "cause"):
            decided = [d for f in _settling(store, [ident]) for d in f.decisions]
            claims = [_claim(store, r.split_ref(store.get(d).occurrence)[0]) for d in decided]
        else:
            claims = [_claim(store, ident)]
        found |= {c.id: c for c in claims}
    return list(found.values())


def _stated(store: Store, project: Project, claim: r.Claim) -> r.Claim:
    """An earlier audit only knows the words of a statement. What it states is read from its page as soon as somebody names evidence for it."""
    if claim.origin is None or claim.origin.namespace.startswith("authored:"):
        return claim
    for item in store.referrers(claim.id, kind="occurrence", role="claim"):
        view, path = current_view(store, item.source), item.locator.path
        if item.status != "resolved" or item.locator.start_byte is None or view is None or path not in view.entries or not view.is_document(path):
            continue
        text = view.text(path)
        page = read_page(view.document(path), item.language, Glossary(project.terms), store.project)
        said = [s.claim for s in page.items if text.byte_of(s.statement.start) < item.locator.end_byte and item.locator.start_byte < text.byte_of(s.statement.end)]
        if len(said) == 1 and squash(said[0].text) == squash(claim.text):
            return replace(claim, context=said[0].context, **{n: getattr(said[0], n) for n in r.MATERIAL})
    return claim


def _within(selector: r.Selector, found: Resolution, other: r.Selector, worker: Assessor) -> bool:
    """Whether new evidence says exactly what was named before: the same value, or what stands in the bare lines of an earlier audit, which no rule can read."""
    if (other.source, other.form, other.path, other.key) == (selector.source, selector.form, selector.path, selector.key) and other.form in r.VALUES:
        return True
    at = found.locator
    if other.form != "lines" or (other.source, other.path) != (selector.source, selector.path) or at is None or at.start_line is None:
        return False
    known = worker.evidence(other.id)[1]  # The lines can have moved since they were named.
    first, last = (known.locator.start_line, known.locator.end_line or known.locator.start_line) if known and known.locator and known.locator.start_line else other.lines
    return first <= at.start_line and (at.end_line or at.start_line) <= last


def _own(store: Store, selector: r.Selector, found: Resolution, worker: Assessor) -> r.Selector:
    """A name for this place. Somebody can have named the same lines, or the same place of a Word file, when other words stood there. That evidence follows its words, so it cannot stand for these."""
    if selector.form != "lines" and selector.at is None:
        return selector
    name, number, where = selector.id, 1, lambda x: x and (x.path, x.start_byte, x.end_byte)
    while store.find(selector.id) is not None:
        known = worker.evidence(selector.id)[1]
        if known is not None and where(known.locator) == where(found.locator):
            break
        number += 1
        selector = replace(selector, id=r.make_id("selector", name, number))
    return selector


def link(config: Path, idents: list[str], *, source: str, path: str | None = None, key: str | None = None, lines: tuple[int, ...] = (), quote: str | None = None, at: str | None = None, option: str | None = None,
         symbol: str | None = None, run: str | None = None, limit: str | None = None, question: str = "behavior", context: bool = False, reason: str, actor: str, seen: Iterable[str] = (), state_dir: Path | None = None, clock: Clock = system_clock) -> Outcome:
    """Say which evidence answers a question about statements. It replaces links that kazproof found itself."""
    project = load_project(config, state_dir=state_dir)
    if not reason.strip():
        raise InvalidInput("a link needs a reason")
    if at is not None and not quote:
        raise InvalidInput("--at says where the words of --quote stand, so name both")
    if source not in {s.id for s in project.sources}:
        raise InvalidInput(f"unknown source {source}, configured sources are {', '.join(s.id for s in project.sources)}")
    name = r.named_id("source", source)
    with open_store(project, readonly=False, clock=clock) as store, untouched(store, seen):
        claims = _statements(store, idents)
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
        selector = r.Selector(id=r.make_id("selector", "reviewed", name, form, path, key, list(lines), quote, *([limit] if limit else []), *([f"at {at}"] if at else [])), rev=1, project=store.project, source=name, form=form, path=path, key=key,
                              lines=lines, quote=quote, limit=limit, at=at)
        result = resolve(selector, view)
        if not result.found:
            if result.status == "ambiguous" and form == "quote":
                raise Conflict(f"{source}/{path}: {result.detail}. Name one with --at, as kazproof read shows it, or longer words")
            raise Conflict(f"{source}/{path}: {result.detail or result.status}")
        unsaid, worker = False, assessor(store, project, moment_of(project, None, clock))
        selector = _own(store, selector, result, worker)
        with store.change("evidence", actor=actor, reason=reason.strip()) as change:
            if store.find(selector.id) is None:
                change.save(selector)
            for claim in claims:
                change.save(r.Binding(id=r.make_id("binding", claim.id, selector.id, question), rev=1, project=store.project, claim=claim.id, selector=selector.id, question=question,
                                      role="context" if context else "decisive"))
                if not context:
                    for other in linked(store, claim.id, question):
                        if other.method == DERIVED or other.selector != selector.id and _within(selector, result, store.get(other.selector), worker):
                            change.save(replace(other, role="none"))
                new = _stated(store, project, claim) if not context else claim
                unsaid = unsaid or limit is None and form in r.VALUES and open_bound(new.predicate, key)
                new = replace(new, disposition="checkable") if new.disposition in ("unclassified", "example") else new  # It is worth checking now.
                if new != claim:
                    saved = change.save(new)
                    for occurrence in store.referrers(claim.id, kind="occurrence", role="claim"):
                        change.save(replace(occurrence, claim=saved.ref))
        place = f"{path}{f':{result.locator.start_line}' if result.locator and result.locator.start_line else ''}{f' {key}' if key else ''}"
    told = [f"linked  {c.text[:160]}" for c in claims[:SHOWN]] + ([f"linked  {len(claims) - SHOWN} more"] if len(claims) > SHOWN else [])
    return Outcome("review link", {"claims": [c.id for c in claims], "selector": selector.id, "question": question, "place": f"{source}/{place}"},
                   [*told, f"  {question}: {source}/{place}{f', a {limit}' if limit else ''}", *([OPEN.format(key=key)] if unsaid else []), "The next audit or watch decides with it."], suppressed=max(0, len(claims) - SHOWN))


def unlink(config: Path, ident: str, *, question: str | None = None, selector: str | None = None, reason: str, actor: str, seen: Iterable[str] = (), state_dir: Path | None = None,
           clock: Clock = system_clock) -> Outcome:
    """Say that evidence does not answer the question. The same link is not made again."""
    project = load_project(config, state_dir=state_dir)
    if not reason.strip():
        raise InvalidInput("removing a link needs a reason")
    with open_store(project, readonly=False, clock=clock) as store, untouched(store, seen):
        claim = _claim(store, ident)
        found = [b for b in linked(store, claim.id, question) if selector in (None, b.selector)]
        if not found:
            raise Conflict(f"{claim.id} has no such link")
        with store.change("evidence", actor=actor, reason=reason.strip()) as change:
            for binding in found:
                change.save(replace(binding, role="none", method=None, agreed=None))
        rows = [{"selector": b.selector, "question": b.question} for b in found]
    return Outcome("review unlink", {"claim": claim.id, "removed": rows}, [f"unlinked  {claim.text[:160]}", *(f"  {x['question']}: {x['selector']}" for x in rows)])


def _settling(store: Store, idents: list[str]) -> list[r.Finding]:
    """Findings, also all of those that belong to a named cause, whether somebody has confirmed it or not."""
    found: dict[str, r.Finding] = {}
    for ident in idents:
        record = store.find(ident)
        if record is None and (offered := next((p for p in causes.proposals(store) if p.id == ident), None)):
            found.update((f.id, f) for f in offered.members)
            continue
        record = record or store.get(ident)
        if record.kind not in ("finding", "cause"):
            raise InvalidInput(f"name a finding or a cause, {ident} is a {record.kind}")
        for item in [record] if record.kind == "finding" else map(store.get, record.members):
            found[item.id] = item
    return list(found.values())


def triable(store: Store, item: r.Finding, actor: str, *, status: str | None = None, severity: str | None = None) -> None:
    """Whether this person can give the finding this state or severity now."""
    if item.status in ("closed", "withdrawn"):
        raise Conflict(f"{item.id} is {item.status}")
    if status and item.status == "awaiting_verification":
        raise Conflict(f"{item.id} is corrected and waits for its verification. Use kazproof fix verify, or kazproof review withdraw if it was never wrong")
    if status in ("accepted", "deferred") or severity and r.SEVERITIES.index(severity) > r.SEVERITIES.index(item.severity):
        _impartial(store, item, actor, "decide that")


def _impartial(store: Store, found: r.Finding, actor: str, what: str) -> None:
    """Whoever corrects something cannot make its finding smaller or go away."""
    if found.cause and any(person(actor) in editors(store, f) for f in fixes(store, found.cause)):
        raise Conflict(f"{actor} edited a correction of {found.id}, somebody else has to {what}")


def triage(config: Path, idents: list[str], *, status: str | None = None, owner: r.Owner | None = None, severity: r.Severity | None = None, impact: str | None = None, until: str | None = None, reason: str, actor: str,
           seen: Iterable[str] = (), state_dir: Path | None = None, clock: Clock = system_clock) -> Outcome:
    """Decide who acts on a finding, how grave it is, and whether it can wait. None of that closes it as corrected."""
    project = load_project(config, state_dir=state_dir)
    values = {k: v for k, v in (("owner", owner), ("severity", severity), ("impact", (impact or "").strip())) if v}
    if not reason.strip():
        raise InvalidInput("a decision needs a reason")
    if not values and status is None:
        raise InvalidInput("say what you decide with --status, --owner, --severity or --impact")
    if until is not None and (status not in ("accepted", "deferred") or not is_time(until)):
        raise InvalidInput("--until belongs to --status accepted or deferred and expects a UTC time such as 2027-07-01T00:00:00Z")
    if status == "accepted" and until is None:
        raise InvalidInput("an accepted finding needs --until, no exception lasts for ever")
    with open_store(project, readonly=False, clock=clock) as store, untouched(store, seen):
        if until is not None and until <= utc_text(store.clock()):
            raise InvalidInput(f"{until} is over")
        if until is not None and until <= (moment := (evaluated(store) or {}).get("moment", "")):
            raise InvalidInput(f"{until} is over for the last evaluation, which was made for {moment}")
        found = _settling(store, idents)
        for item in found:
            triable(store, item, actor, status=status, severity=severity)
        with store.change("triage", actor=actor, reason=reason.strip()) as change:
            for item in found:
                now = decided(item, **values) if values else item
                if status:
                    extra = {k: v for k, v in (plain(now.extra) or {}).items() if k != "until"}
                    now = replace(now, status=status, reason=reason.strip(), extra={**extra, **({"until": until} if until else {})} or None)
                change.save(now)
        rows = [store.get(f.id) for f in found]
    return Outcome("review triage", {"findings": [r.to_wire(f) for f in rows]}, [f"{f.status}  {f.severity}  {f.owner}  {f.title[:160]}" for f in rows])


def withdrawable(store: Store, item: r.Finding, actor: str) -> None:
    """It takes two people. One looked at the evidence and found that the statement is right, and another one agrees."""
    if item.status in ("closed", "withdrawn"):
        raise Conflict(f"{item.id} is {item.status}")
    for decision in map(store.get, item.decisions):
        keys, said = about(item).get(decision.id, []), said_of(decision)
        if granted(said, keys):
            if own := next((said[k]["actor"] for k in keys if same_person(said[k]["actor"], actor)), None):
                raise Conflict(f"{own} decided that the statement is right, somebody else has to withdraw the finding")
            continue
        then, now = (r.split_ref(store.get(x).claim)[0] for x in (decision.occurrence, r.split_ref(decision.occurrence)[0]))
        if decision.verdict != "supported" or decision.method != "review" or then != now:  # The place can have other words since then.
            raise Conflict(f"nobody has looked at the evidence and found that {store.get(decision.occurrence).ref} is right. Use kazproof review decide first")
        if same_person(decision.actor, actor):
            raise Conflict(f"{actor} decided that the statement is right, somebody else has to withdraw the finding")
    _impartial(store, item, actor, "withdraw it")


def withdraw(config: Path, idents: list[str], *, reason: str, actor: str, seen: Iterable[str] = (), state_dir: Path | None = None, clock: Clock = system_clock) -> Outcome:
    """The finding was wrong, not the page. That needs a person who looked at the evidence, and another one who agrees."""
    project = load_project(config, state_dir=state_dir)
    if not reason.strip():
        raise InvalidInput("a withdrawal needs a reason")
    with open_store(project, readonly=False, clock=clock) as store, untouched(store, seen):
        found = _settling(store, idents)
        for item in found:
            withdrawable(store, item, actor)
        with store.change("withdraw", actor=actor, reason=reason.strip()) as change:
            for item in found:
                change.save(replace(item, status="withdrawn", reason=reason.strip()))
            settle(store, change, found)
    return Outcome("review withdraw", {"withdrawn": [f.id for f in found]}, [f"withdrawn  {f.title[:160]}" for f in found])


def drop(store: Store, change: Change, found: Iterable[r.Occurrence], *, actor: str) -> None:
    """Somebody confirmed that these statements are gone. That answers the question whether they were lost."""
    pending = waiting(store)
    for occurrence in found:
        change.save(replace(occurrence, state="removed"))
        for packet in pending.get(occurrence.id, ()):
            change.save(replace(packet, status="answered", assignee=actor))


def lost(store: Store, found: Iterable[r.Occurrence]) -> list[r.Occurrence]:
    """Those that nobody finds in their documents any more. Of a sentence of an earlier audit the line can be known, although the page has other words."""
    today = present.newest(store)
    gone = [o for o in found if o.status == "missing" or o.status == "unresolved" and o.method == "import" and today.of(o).became == present.CHANGED]
    if not gone:
        raise Conflict("the statement is still in its document. Only one that kazproof watch could not find any more can be removed")
    return gone


def remove(config: Path, idents: list[str], *, reason: str, actor: str, seen: Iterable[str] = (), state_dir: Path | None = None, clock: Clock = system_clock) -> Outcome:
    """Confirm that a lost statement was removed on purpose. Its history stays."""
    project = load_project(config, state_dir=state_dir)
    if not reason.strip():
        raise InvalidInput("a removal needs a reason")
    with open_store(project, readonly=False, clock=clock) as store, untouched(store, seen):
        found = lost(store, (store.get(i) for ident in idents for i in places(store, ident)[0]))
        gone = {o.id for o in found}
        with store.change("remove", actor=actor, reason=reason.strip()) as change:
            drop(store, change, found, actor=actor)
            for finding in store.heads("finding"):
                open_ = finding.status not in ("closed", "withdrawn", "accepted", "awaiting_verification")
                if open_ and all(r.split_ref(store.get(d).occurrence)[0] in gone for d in finding.decisions):
                    change.save(replace(finding, status="awaiting_verification", reason=f"The statement was removed. {reason.strip()}"))
        rows = [{"occurrence": o.id, "place": title(store, o.id)} for o in found]
    return Outcome("review remove", {"removed": rows}, [f"removed  {x['place']}" for x in rows])
