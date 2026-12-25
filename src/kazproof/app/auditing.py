"""Evaluate statements against the newest snapshots and keep decisions, findings and review work current."""
from __future__ import annotations

from collections import Counter
from collections.abc import Callable, Collection, Iterable, Iterator, Mapping
from dataclasses import replace
from pathlib import Path
from typing import Any, Literal, Protocol

from ..domain import records as r
from ..domain.errors import Cancelled, InvalidInput
from ..domain.wire import canonical, digest, loads, plain, utc_text
from ..evidence.assess import ENGINE, Assessment, Assessor, decision_id
from ..evidence import judged
from ..evidence.comparisons import method
from ..evidence.links import PAIRED, SITE_PAGE, apart_from_itself, decisions, names_itself, proofs, unclassified
from ..evidence.view import View
from ..observe import affected
from ..project import Project, load_project
from ..sources.manifest import READ
from ..sources.select import first
from ..storage.store import Change, Clock, Store, system_clock
from . import comparing, extracting, linking, pairing, present, returning, settling, surface, switching
from .capture import completeness, current_view, dated, latest_snapshot, source_record, take, view_of
from .findings import WAITS, findings_for, lapse, regressed
from .following import CHECKS, Captures, evaluated, looked, silent
from .outcome import GAPS, Outcome, count, table, unread_line
from .pairs import captured, not_compared
from .policy import moment_of, policy_digest, rule_wire
from .reader import quick
from .tracing import title
from .waiting import each, stopped
from .workspace import open_store

BATCH = 1000
COMPARED = "compared"  # where a run names what it kept about the comparisons of whole pages
WHOLE = {"pages": ("page", {"supported": "shown as written", "contradicted": "shown differently", "conflict": "in conflict", "insufficient": "not compared completely", "partial": "compared partly"}),
         "versions": ("translation", {"supported": "as the original", "contradicted": "different", "conflict": "in conflict", "insufficient": "not compared completely", "partial": "compared partly"})}


class Reports(Protocol):
    """Tells what an evaluation changes."""

    def row(self, item: Assessment) -> dict[str, Any] | None:
        """Before the batch is written."""

    def settle(self, row: dict[str, Any]) -> dict[str, Any]:
        """After it is written."""


def cancelled() -> bool:
    """Checked between batches."""
    return stopped()


def assessor(store: Store, project: Project, moment: str, *, reuse: bool = False, current: Callable[[str], View | None] | None = None, anew: bool = False) -> Assessor:
    """`current` gives other captures than the newest ones. `anew` compares whole pages also if nothing changed that their answers rest on."""
    base = evaluated(store) or {}
    return Assessor(store, [source_record(project, s) for s in project.sources], project.rules, moment,
                    current=current or (lambda source: current_view(store, source)), older=lambda ident: view_of(store, store.get(ident)), reuse=reuse,
                    looked=looked(store), since=base.get("statements", 0), max_age=project.max_age_days,
                    pairs=pairing.specs(project), past=lambda source: pairing.past(store, source), judge=project.judge, compared=None if anew else lambda: _compared(store))


def _compared(store: Store) -> Mapping[str, Any]:
    """What the last evaluation kept about each comparison of whole pages. Without it they are only compared once more."""
    last = store.latest(*CHECKS)
    kept = last.stats.get(COMPARED) if last else None
    return loads(store.blobs.get(kept).decode("utf-8"), "comparisons of pages") if kept and store.blobs.has(kept) else {}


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
    for ident in sorted({item.occurrence.id for item in items}):
        for packet in pending.get(ident, ()):
            if packet.id not in needed:
                change.save(replace(packet, status="expired"))
    for item in items:
        for record in item.records:
            change.save(record)
        if item.decision is None:
            continue
        if item.state in ("stale", "gone") and (packet := packet_for(store, item, run, ordinal)) is not None:
            change.save(packet)
    for finding in findings_for(store, items):
        keep(store, change, finding)


def keep(store: Store, change: Change, finding: r.Finding) -> None:
    for record in (change.save(finding), *regressed(store, finding)):
        change.save(record)


def inputs(store: Store, project: Project, moment: str) -> dict[str, Any]:
    """Everything that decides the outcome of an evaluation. Equal inputs give equal decisions."""
    snapshots = {s.id: v.id if (v := latest_snapshot(store, r.named_id("source", s.id))) else None for s in project.sources}
    return {"engine": ENGINE, "policy": policy_digest(project), "moment": moment, "snapshots": snapshots,
            "statements": store.last_change(affected.AUTHORED, ignoring=affected.EVALUATION),
            "sources": {s.id: {k: v for k, v in plain(source_record(project, s)).items() if k not in ("id", "rev", "project")} for s in project.sources},
            "rules": [rule_wire(x) for x in project.rules], "judge": project.judge, **store.mark, **({"pairs": [{"method": method(s), **plain(s)} for s in specs], "captured": pairing.captured(store, project)} if (specs := pairing.specs(project)) else {}), **({"max_age_days": project.max_age_days} if project.max_age_days else {})}


def unasked(store: Store, worker: Assessor) -> set[str]:
    """Statements that `assess` has nothing to say about: they stand where the newest capture has them, nobody named evidence for them, and nobody ever answered anything about them. In a large project these are nine of ten."""
    known = quick(store)
    asked, answered = {claim for _, claim in known.values("binding", "claim")}, {place for _, place in known.pointing("decision", "occurrence")}
    return {ident for ident, claim, source, snapshot, status, start, method in known.values("occurrence", "claim", "source", "snapshot", "status", "locator.start_byte", "method", state=("current", "archived", "draft", "unknown"))
            if ident not in answered and r.split_ref(claim)[0] not in asked and method not in PAIRED and status in ("resolved", "unresolved") and start is not None and (view := worker.view(source)) is not None and snapshot == view.snapshot}


def evaluate(store: Store, project: Project, moment: str, *, actor: str, reuse: bool = False, only: Mapping[str, Any] | None = None,
             operation: str = "audit", reporter: Reports | None = None,
             confirmed: Iterable[tuple[str, str]] = (), noted: Mapping[str, Any] | None = None, anew: bool = False) -> r.Run:
    """Assess occurrences in durable batches. Repeating an interrupted run continues behind the last batch.

    `reporter` turns assessments into rows, which are saved with their batch.
    `noted` is kept with the finished run, so that the next one can tell what is new.
    """
    idents = store.by_place(only)  # Page by page, so that a page with many statements is read once. A finding about many pages has the words of the first one, so every evaluation needs this order.
    with store.change("sources", actor=actor, reason="Configured sources") as change:
        for source in project.sources:
            change.save(source_record(project, source))
    switching.follow(store, project, actor=actor)
    basis = inputs(store, project, moment)
    run = store.start_run(operation, digest([basis, operation, reuse, idents if only is not None else "by place"]), owner=actor)
    saved, resumed = store.run(run.id).stats or {}, run.cursor > 0
    rows, total, ended = list(plain(saved.get("rows", ()))), saved.get("assessed", 0), list(saved.get("ended", ()))
    if over := lapse(store, moment):
        with store.change("lapse", actor=actor, reason=f"Exceptions that ended before {moment}") as change:
            for finding in over:
                keep(store, change, finding)
            ended += [f.id for f in over]
            run.advance(run.cursor, {**basis, "assessed": total, "rows": rows, "ended": ended})  # Together with the findings, or a run that is ended here would never tell of them.
    basis["ended"] = ended
    if gone := dropped(store):
        with store.change(operation, actor=actor, reason="Statements that nobody makes any more") as change:
            for finding in gone:
                keep(store, change, finding)
    run.advance(run.cursor, {**basis, "assessed": total, "rows": rows})
    worker, pending = assessor(store, project, moment, reuse=reuse, anew=anew), waiting(store)
    worker.confirmed = frozenset(confirmed)
    bare = unasked(store, worker)
    for start in range(run.cursor, len(idents), BATCH):
        if cancelled():
            raise Cancelled(f"stopped after {run.cursor} of {len(idents)} statements, repeat the command to continue")
        batch = idents[start:start + BATCH]
        items = [a for ident in each(batch, "Checking every statement and every pair of pages", start, len(idents)) if ident not in bare for a in worker.assess(ident)]
        changed = [row for item in items if (row := reporter.row(item)) is not None] if reporter else []
        total += len(items)
        with store.change(operation, actor=actor, reason=f"Evaluated at {moment}") as change:
            write(store, change, items, run.id, start + 1, pending)
            rows += [reporter.settle(row) for row in changed] if reporter else []
            run.advance(start + len(batch), {**basis, "assessed": total, "rows": rows})
    if weighed := settling.changes(store):  # A document that decides can settle which of two languages is right, also if neither page changed.
        with store.change(operation, actor=actor, reason="What decides between two languages") as change:
            for finding in weighed:
                keep(store, change, finding)
    earlier = {} if operation not in CHECKS or only is None and not resumed else _compared(store)  # What this run did not look at stays known. Each answer is only used again if everything that it rests on is the same.
    kept = {COMPARED: store.blobs.put(canonical({**earlier, **worker.compared}).encode("utf-8"))} if earlier or worker.compared else {}
    # The inputs are kept with the result, so a later run can tell which of them changed. So is the place in the history, to tell what is new since.
    run.finish("completed", {**basis, "assessed": total, "rows": rows, "places": len(idents), "event": store.last_event()[0], **kept, **(noted or {})})
    return store.run(run.id)


def dropped(store: Store) -> list[r.Finding]:
    """Findings about statements that were taken from their page and from the record. Taking them only from the record corrects nothing."""
    store = quick(store)
    result, seen = [], Captures(store)
    for found in [store.get(i) for status in WAITS for i in store.lookup("status", status, kind="finding")]:
        said = [store.get(store.get(d).occurrence) for d in found.decisions]
        if "product" in (found.extra or {}) or not all(o.method not in PAIRED and store.get(o.id).state == "removed" for o in said):
            continue  # A duty of the product does not end because nobody writes about it any more.
        if all(silent(seen, o) for o in said):
            result.append(replace(found, status="awaiting_verification", reason="The statement was removed from its page and from the record.", extra={**(plain(found.extra) or {}), "key": "gone"}))
    return result


def ensure(store: Store, project: Project, moment: str, *, actor: str) -> None:
    """Evaluate unless a completed run already used exactly these inputs."""
    if evaluated(store) != inputs(store, project, moment):
        told = surface.reported(store)
        evaluate(store, project, moment, actor=actor, noted=None if told is None else {surface.GAP: told})


def anchor(store: Store, project: Project, *, actor: str) -> list[str]:
    """Read imported evidence at the revision that the earlier audit used, before anything newer is compared with it."""
    waiting_for: dict[tuple[tuple[str, str], ...], list[str]] = {}
    configured = {r.named_id("source", s.id): s for s in project.sources if s.kind == "git"}
    if not configured:
        return []
    known = set(store.ids("decision"))
    for decision in store.heads("decision", basis="imported", method="import"):
        ident = r.split_ref(decision.occurrence)[0]
        if decision_id(ident, decision.question) not in known:
            wanted = (decision.extra or {}).get("revisions") or {}
            waiting_for.setdefault(tuple(sorted(wanted.items())), []).append(ident)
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


def unopened(store: Store, described: Iterable[Mapping[str, Any]] = ()) -> Iterator[tuple[str, str]]:
    """Captured documents that nobody has read yet, by source and path, so nobody knows what they say. A plain `audit` does not read the statements of a source before `extract` or `compare` did it once.
    As for an approval, a page counts as read if a person reviewed all of it, or if it was compared as a whole with the page that it comes from. A document that decides also does if somebody named evidence in it. `described` are the sites and translations of the evaluation."""
    seen = {(source, path) for _, source, path, status, name in store.values("coverage", "source", "path", "status", "method") if status == "checked" or name == extracting.METHOD_COVERAGE and status != "not_inspected"}
    views = [(source, view) for source in store.heads("source") if source.role in extracting.ROLES and (view := current_view(store, source.id)) is not None]
    left = [(source, path) for source, view in views for path, entry in view.entries.items() if entry.status in READ and (view.is_document(path) or view.is_foreign(path)) and (source.id, path) not in seen]
    if not left:  # As after every check of the window. The rest reads much more.
        return
    own = {r.named_id("source", x["rendered"]): tuple(x["own"]) for x in described if "own" in x}
    compared, cited = pairing.examined(store), {(source, path) for _, source, path in store.values("selector", "source", "path")}
    for source, path in left:
        if (source.id, path) not in compared and not (source.role == "obligation" and (source.id, path) in cited) and not first(own.get(source.id, ()), path):
            yield source.id, path


def unfound(store: Store, today: present.Today | None = None) -> set[str]:
    """Statements that are not at their place in the documents. If only an earlier audit has answered, a sentence that holds the old words and more counts as well: a "not" or a condition in it can make it another one, so nobody can tell whether the old answer still holds. It does not count any more as soon as a rule or a person here has answered, or somebody confirmed or accepted the finding."""
    store = quick(store)
    here = {r.split_ref(d.occurrence)[0] for d in decisions(store) if d.basis != "imported"}
    for finding in store.heads("finding", status=("triaged", "proposed", "applied", "awaiting_verification", "accepted")):
        here.update(r.split_ref(store.get(d).occurrence)[0] for d in finding.decisions)
    today, found, open_ = today or store.today, set(), []
    for item in store.heads("occurrence"):
        if item.state == "removed" or item.method in PAIRED:
            continue
        if item.status != "resolved":
            found.add(item.id)
        elif item.method == "import" and item.id not in here:
            open_.append(item)
    said = dict(store.values("claim", "text")) if open_ else {}
    return found | {o.id for o in open_ if not today.alone(o, said[r.split_ref(o.claim)[0]]) and today.of(o).became == present.UNREAD}


def standing(store: Store, basis: Mapping[str, Any] | None = None, lost: Collection[str] | None = None) -> dict[str, Any]:
    """Totals of the current state, computed from the records alone. A frozen state has no runs, so its `basis` is given. `lost` is what `unfound` says, if somebody asked it already."""
    known, store = basis or evaluated(store) or {}, quick(store)
    verdicts: Counter[str] = Counter()
    rests: Counter[str] = Counter()
    whole: dict[str, Counter[str]] = {name: Counter() for name in WHOLE}
    decided = set()
    current, shown_ = [], {o.id: "pages" if o.method == SITE_PAGE else "versions" for o in store.heads("occurrence", method=PAIRED)}
    for decision in decisions(store):
        decided.add(place := r.split_ref(decision.occurrence)[0])
        if place in shown_:
            whole[shown_[place]][decision.verdict] += 1  # A whole page is no statement of a document.
            continue
        current.append(decision)
        verdicts[decision.verdict] += 1
        rests[decision.basis] += 1
    needless = exemption(store, known.get("moment"))
    beside = comparing.beside(store)
    places: Counter[str] = Counter()
    linked: Counter[str] = Counter()
    ruling = {s.id for s in store.heads("source") if s.role == "obligation"}
    demands = set(store.ids("claim", disposition="checkable", modality=("must", "must_not"))) if ruling else set()
    bare: list[str] = []  # what is said without evidence, once for each place
    duties = 0  # What a policy demands and nobody compared with the product. Many duties bind people, so this alone is no gap.
    for occurrence in store.heads("occurrence"):
        if occurrence.state != "removed" and occurrence.id not in shown_:
            places[occurrence.status] += 1
            linked[how := "decided" if occurrence.id in decided else needless(occurrence) or stands(beside, occurrence.id)] += 1
            if how == "unlinked":
                bare.append(r.split_ref(occurrence.claim)[0])
        duties += occurrence.state == "current" and occurrence.source in ruling and occurrence.id not in decided and r.split_ref(occurrence.claim)[0] in demands
    telling = comparing.tellings(store, bare)
    told = sum(telling[x] for x in bare)
    found = list(store.heads("finding"))
    findings = Counter(f.status for f in found)
    severity = Counter(f.severity for f in found if f.status not in r.IDLE)
    owners = Counter(f.owner for f in found if f.status not in r.IDLE)
    evidence = Counter(e.status for e in proofs(store))
    packets = [p for p in store.heads("packet") if p.status in ("open", "claimed")]
    undecided = sum(d.method == "unjudged" for d in current)
    sort = lambda c: dict(sorted(c.items()))  # noqa: E731
    pairs = Counter(c.relation for c in comparing.work(store))
    on = bool(known.get("judge", basis is None))  # A state that was frozen before there was a judge has none.
    again = sum(judged.asks(store, p, on) for p in packets)
    doubted = sum(judged.doubted(f, [store.get(d) for d in f.decisions], on) for f in found)
    shown = surface.recorded(store)
    return {"verdicts": sort(verdicts), **{k: sort(v) for k, v in whole.items()}, "comparisons": sort(pairs), "basis": sort(rests), "occurrences": sort(places), "unfound": len(unfound(store) if lost is None else lost), "unlinked": linked["unlinked"], "stated": told, "agreeing": linked["agrees"], "differing": linked["differs"], "set_aside": linked["set aside"],
            "findings": sort(findings), "severity": sort(severity), "owners": sort(owners), "evidence": sort(evidence), "review": len(packets) - again, "again": again,
            "undecided": undecided, "unclassified": len(unclassified(store, decided)), "duties": duties,
            "undocumented": sum(len((c.extra or {}).get(surface.GAP, ())) for c in shown), "unread": sum(bool(c.inaccessible) for c in shown),
            **{name: len(store.ids("coverage", method=extracting.METHOD_COVERAGE, status=status)) for name, status in (("unread_pages", "inaccessible"), ("partial_pages", "partial"))}, "waiting_pages": sum(1 for _ in unopened(store, known.get("pairs", ()))), "judge": on, "unjudged": rests["verified"] - undecided if on else 0, "doubted": doubted}


def exemption(store: Store, moment: str | None) -> Callable[[r.Occurrence], str]:
    """Why a statement needs no evidence, or an empty text."""
    quiet = {i for kind in ("narrative", "example") for i in store.lookup("disposition", kind, kind="claim")} | {i for i, text in store.values("claim", "text") if names_itself(text)}
    ruling = {s.id for s in store.heads("source") if s.role == "obligation"}  # What a policy demands is evidence for others.

    def why(occurrence: r.Occurrence) -> str:
        if r.split_ref(occurrence.claim)[0] in quiet:
            return "asserts nothing"
        if occurrence.source in ruling:
            return "governs"
        return "set aside" if occurrence.state in ("archived", "draft") or occurrence.ended and moment and occurrence.ended <= moment else ""  # Nobody is told this now.
    return why


def stands(beside: Mapping[str, r.Comparison], ident: str) -> str:
    """How a statement without an answer stands to the documents that decide: agrees, differs, or unlinked if none of them was found to say something about it."""
    return "unlinked" if (pair := beside.get(ident)) is None else "agrees" if pair.relation in comparing.AGREES else "differs"


LACKING = ("evidence", "proof", "agrees")


def lacks(store: Store, what: str) -> set[str]:
    """The statements that keep a check incomplete, as `standing` counts them. Without `evidence`: they need some, and nobody named any and no document that decides was found to speak of them.
    `agrees`: a document that decides says the same, and nobody confirmed it. Without `proof`: their evidence was compared and does not show enough, or a person said so."""
    store = quick(store)
    current = [d for d in decisions(store) if store.get(r.split_ref(d.occurrence)[0]).method not in PAIRED]
    if what == "proof":
        return {r.split_ref(d.occurrence)[0] for d in current if d.verdict in ("insufficient", "partial") and d.method != "unjudged"}
    needless, decided = exemption(store, (evaluated(store) or {}).get("moment")), {r.split_ref(d.occurrence)[0] for d in current}
    beside, wanted = comparing.beside(store), "agrees" if what == "agrees" else "unlinked"
    return {o.id for o in store.heads("occurrence") if o.state != "removed" and o.method not in PAIRED and o.id not in decided and not needless(o) and stands(beside, o.id) == wanted}


def reach(state: dict[str, Any], captures: str) -> Literal["complete", "waiting", "partial"]:
    """How far a check came. This is the only place that decides it, for every command, page, report and format. `captures` is what `completeness` says about the sources.
    `partial`: something required is unknown, unresolved or waits for a reviewer, or there was nothing that could have been examined. `waiting`: every question in the scope has an answer, but there are documents that nobody has read, so nobody may call it complete.
    A command ends without a gap then, because only the statements that somebody named and the documents that were read are its scope. `watch` and the check of a change ask something else in `Seen`: whether what they compare was there."""
    open_ = bool(not examined(state) or any(state[k].get(v) for k in ("verdicts", *WHOLE) for v in ("insufficient", "partial")) or state["unlinked"] or state["agreeing"] or state["review"] or state.get("again") or state["comparisons"] or state["undocumented"] or state["unread"] or state["unread_pages"] or state["partial_pages"]
                or state["unfound"] or any(n for k, n in state["evidence"].items() if k not in ("resolved", "moved")))
    return "partial" if open_ or captures != "complete" else "waiting" if state["waiting_pages"] else "complete"


def examined(state: dict[str, Any]) -> bool:
    """Whether there was anything that could be right or wrong. An audit that looked at nothing must not seem to have found nothing."""
    return bool(state["occurrences"]) or any(state[name] for name in WHOLE)


def never_read(store: Store, names: Iterable[str]) -> list[str]:
    """Captured sources that should say something, and from which nothing is known."""
    known = {*extracting.extracted(store), *store.distinct("occurrence", "source"), *store.distinct("selector", "source")}

    def silent(ident: str) -> bool:
        if ident in known or (view := current_view(store, ident)) is None or not view.entries:
            return False
        return store.get(ident).role in ("publication", "translation", "obligation")
    return [name for name in names if silent(r.named_id("source", name))]


def never_line(state: dict[str, Any], never: list[str]) -> list[str]:
    if never:
        return [f"Never read: {', '.join(never)}. Use kazproof extract to find what their pages state"]
    return [] if examined(state) else ["Nothing was examined, because no source holds a statement"]


READING = {"unread_pages": "that could not be read", "partial_pages": "read in part"}


def summary_line(state: dict[str, Any]) -> str:
    verdicts = {k: n - (state["undecided"] if k == "insufficient" else 0) for k, n in state["verdicts"].items()}
    carried = state["basis"].get("imported", 0)
    parts = [f"{n} {k}" for k, n in verdicts.items() if n > 0] + ([f"{n} of these judged by AI"] if (n := state["basis"].get("judged", 0)) else []) + ([f"{state['unjudged']} of these found by rules, not judged yet"] if state.get("unjudged") else []) + ([f"{state['again']} that the judge has to look at again"] if state.get("again") else []) + ([f"{carried} of these said by the earlier audit only"] if carried else []) + [f"{count(n, noun)} {told[k]}" for name, (noun, told) in WHOLE.items() for k, n in state[name].items()] + ([f"{state['unlinked']} without evidence"] if state["unlinked"] else []) + ([f"{state['agreeing']} agreeing with a document that decides"] if state["agreeing"] else [])
    return ", ".join([*parts, f"{count(state['review'] + state['undecided'], 'statement')} waiting for a person", count(open_findings(state), "open finding") + (f" ({_owners(state)})" if open_findings(state) else "") + (f", {state['doubted']} of them not judged yet" if state.get("doubted") else ""),
                      *([f"{count(apart, 'finding')} no longer compared"] if (apart := state["findings"].get("uncompared", 0)) else []),
                      *([count(sum(state["comparisons"].values()), "point") + " to review in documents"] if state["comparisons"] else []),
                      *([count(state["undocumented"], "public name") + " in no document"] if state["undocumented"] else []),
                      *([f"{count(state[k], 'page')} {told}" for k, told in READING.items() if state[k]])])


def _owners(state: dict[str, Any]) -> str:
    """Who has to act, and how many corrections nobody has verified."""
    corrected = state["findings"].get("awaiting_verification", 0)
    return ", ".join([*(f"{owner} {n}" for owner, n in sorted(state["owners"].items())), *([f"{corrected} to verify"] if corrected else [])])


def open_findings(state: dict[str, Any]) -> int:
    return sum(n for k, n in state["findings"].items() if k not in r.IDLE)


def reevaluate(store: Store, project: Project, moment: str, *, actor: str) -> tuple[Any, ...]:
    """Read, link and compare what the newest captures hold, and evaluate every linked statement. Returns what each step told, and the run."""
    switching.follow(store, project, actor=actor)
    returning.refresh(store, actor=actor)
    read = extracting.refresh(store, project, extracting.extracted(store), actor=actor)
    links = linking.refresh(store, project, actor=actor)
    public = surface.refresh(store, project, actor=actor)
    shown = pairing.refresh(store, project, actor=actor)
    pairs = comparing.follow(store, project, moment, actor=actor)
    return read, links, public, shown, pairs, evaluate(store, project, moment, actor=actor, noted={surface.GAP: surface.gaps(store)}).id


def audit(config: Path, *, as_of: str | None = None, capture: bool = True, state_dir: Path | None = None, actor: str = "operator",
          clock: Clock = system_clock, permissions: Path | None = None) -> Outcome:
    from . import judge_queue  # It asks for what is defined here.
    project = load_project(config, state_dir=state_dir, permissions=permissions)
    moment = moment_of(project, as_of, clock)
    with open_store(project, readonly=False, clock=clock) as store:
        notes = anchor(store, project, actor=actor) if capture else []
        reports = take(store, project, project.sources, actor=actor, capture=capture)
        read, links, public, shown, pairs, run = reevaluate(store, project, moment, actor=actor)
        state, never = standing(store), never_read(store, [s.id for s in project.sources])
        silent = extracting.unread(store, read, extracting.extracted(store))
        views = {s.id: view for s in project.sources if (view := current_view(store, r.named_id("source", s.id))) is not None}
        judge = judge_queue.told(store, project)
    gaps = [{"source": x["source"], **g} for x in reports for g in x["gaps"]] + silent + links.notes + shown.notes + pairs.notes + (public.notes if public else [])
    partial = reach(state, completeness(reports)) == "partial"
    opened, carried = open_findings(state), state["basis"].get("imported", 0)
    lines = [f"Evaluated at {moment}", *table([*state["verdicts"].items(), *([("judged by AI", n)] if (n := state["basis"].get("judged", 0)) else []), *([("found by rules, not judged yet", state["unjudged"])] if state["unjudged"] else []), *([("the judge has to look again", state["again"])] if state["again"] else []), *([("said by the earlier audit only", carried)] if carried else []), *((f"{noun}s {told[k]}", n) for name, (noun, told) in WHOLE.items() for k, n in state[name].items()), ("open findings", f"{opened}  ({_owners(state)})" + (f", {state['doubted']} of them found by rules and not judged yet" if state["doubted"] else "") if opened else 0), *([("findings no longer compared", apart)] if (apart := state["findings"].get("uncompared", 0)) else []), ("not linked", state["unlinked"]), *([("agree, not confirmed", state["agreeing"])] if state["agreeing"] else []),
                                               ("statements waiting for a person", state["review"] + state["undecided"]),
                                               *([("points to review in documents", f"{sum(state['comparisons'].values())}  ({', '.join(f'{k} {n}' for k, n in state['comparisons'].items())})")] if state["comparisons"] else []),
                                               *([("statements that were not found again", state["unfound"])] if state["unfound"] else []),
                                               *([("statements that nobody classified", state["unclassified"])] if state["unclassified"] else []),
                                               *([("public names in no document", state["undocumented"])] if state["undocumented"] else []),
                                               *([("duties not compared with the product", state["duties"])] if state["duties"] else []),
                                               *((f"pages {told}", state[k]) for k, told in READING.items() if state[k])])]
    lines += never_line(state, never)
    lines += [f"The earlier audit cannot be confirmed. {x}" for x in notes]
    if links.new:
        lines.append(f"Linked {count(links.new, 'statement')} to command lines in the code")
    if state["agreeing"]:
        lines.append("Statements that agree with a document that decides wait for somebody who compares both sentences, because KazProof can be wrong. kazproof statements --lacking agrees shows both sentences, and kazproof review accept confirms the pairs that you name, or with --relation same all pairs with exactly the same words")
    if state["undocumented"]:
        lines.append("Use kazproof inventory to see the public names that no document describes")
    told = list(dict.fromkeys(unread_line(g, "Incomplete" if partial else "Note") for g in gaps))
    lines += told[:GAPS] + ([f"{len(told) - GAPS} more gaps in --json"] if len(told) > GAPS else [])
    if apart := not_compared(captured(project, views)):
        lines.append(f"The pages in {' and '.join(apart)} are not compared with the same pages in {project.languages[0]}. kazproof settings pairs shows which ones belong together")
    if partial:
        lines.append("Incomplete. Use kazproof next for the work that is left, or kazproof explain with a claim." if examined(state) else "Incomplete.")
    lines += judge_queue.next_lines(judge)
    return dated(Outcome("audit", {"moment": moment, "state": state, "never_read": never, "gaps": gaps, "judge": judge}, lines, "findings" if opened else "ok",
                         completeness="partial" if partial else "complete", run=run,
                         revisions={x["source"]: x["revision"] for x in reports if x["revision"]}, diagnostics=gaps), reports)


def explain(config: Path, ident: str, *, as_of: str | None = None, state_dir: Path | None = None, clock: Clock = system_clock) -> Outcome:
    """Passages, evidence, alternatives and history behind the current answer."""
    project = load_project(config, state_dir=state_dir)
    moment = moment_of(project, as_of, clock)
    if ident.startswith(("comparison:", "cause:")):  # Both stand in the lists beside the others.
        raise InvalidInput("explain expects a claim, occurrence, decision or finding ID. For a comparison or a cause, kazproof next shows both sides and the evidence")
    with open_store(project, clock=clock) as store:
        record, about, mark = store.get(ident), [], None
        if record.kind == "finding":
            about, mark = _finding(store, record), (record.extra or {}).get(judged.MARKED)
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
        pair, today = any(o.method in PAIRED for o in occurrences), present.Today(store, worker.view)
        places, lines = [], [*about, claim.text, *table([("claim", claim.ref), *([] if pair else [("scope", _scope(claim.scope)), ("states", _predicate(claim))])])]
        for occurrence in occurrences:
            items = worker.assess(occurrence.id)
            place = {"occurrence": r.to_wire(occurrence), "questions": [], **(now := today.beside(occurrence))}
            lines += [f"{title(store, occurrence.id)}  {occurrence.language}  {occurrence.status}", *(f"  {x}" for x in (present.told(now["today"]) if now else ()))]
            for item in items:
                place["questions"].append(_question(store, item))
                if item.decision is None:
                    continue
                lines.append(f"  {item.question}: {item.decision.verdict}{'' if item.state == 'fresh' else f' ({item.state})'}  {item.decision.reason}")
                if item.decision.basis == judged.BASIS:
                    said = judged.before(store, item.decision)
                    lines.append(f"    judged by AI, {item.decision.actor}, {item.decision.decided_at[:10]}" + (f". Before that {'rules' if said['by'] == judged.RULES else 'the earlier audit'} said {said['says']}" if said["says"] else ""))
                    lines += [f"      proof  {x[:300]}" for x in item.decision.citations]
                elif item.decision.basis == "verified" and project.judge and item.decision.method != "unjudged" and not mark:
                    lines.append("    found by rules, not judged yet")
                if item.decision.basis == "imported":
                    lines.append(f"    from the earlier audit{f', {item.decision.decided_at[:10]}' if item.decision.decided_at else ''}, not judged again here")
                lines += [f"    changed: {x}" for x in item.reasons]
                if "suggested" in (item.decision.extra or {}):
                    lines.append(f"    {item.decision.actor} took over what a model suggested, {item.decision.extra['model']}{' (simulated)' if item.decision.extra['simulated'] else ''}")
                if not pair and (found := store.find(r.make_id("finding", item.decision.id))) is not None:
                    lines.append(f"    finding for {found.owner}: {'  '.join(x for x in (found.severity, found.status, found.actual.removeprefix(item.decision.reason).strip(), found.reason) if x)}")
                for ref in apart_from_itself(store, item.decision):
                    evidence = next((e for e in item.records if e.kind == "evidence" and e.ref == ref), None) or store.get(ref)
                    lines.append(f"    {title(store, evidence.selector)}  {evidence.locator.label() if evidence.locator else evidence.status}"
                                 f"  {' '.join(evidence.excerpt.split())[:160]}")
                lines += [f"    set aside: {why}" for why in dict.fromkeys(why for _, why in (item.ruling.set_aside if item.ruling else ()))]
            places.append(place)
        result = {"claim": r.to_wire(claim), "moment": moment, "occurrences": places}
    return Outcome("explain", result, lines)


def _finding(store: Store, found: r.Finding) -> list[str]:
    """What a finding says, and the other places that share it."""
    lines = ["  ".join([*([found.severity] if found.status != "withdrawn" else []), found.status, found.actual]), *([f"  {found.impact}"] if found.impact else []), *([f"  {found.reason}"] if found.reason else [])]
    if len(found.decisions) > 1:
        places = [title(store, r.split_ref(store.get(d).occurrence)[0]) for d in found.decisions]
        lines += [f"  in {count(len(places), 'place')}", *(f"    {x}" for x in places[:20]), *([f"    and {len(places) - 20} more"] if len(places) > 20 else [])]
    if mark := (found.extra or {}).get(judged.MARKED):  # The answer about the two pages below sums up all of their differences, and this one was judged alone.
        lines += [f"  judged by AI, {mark['by']}, {mark['at'][:10]}: {mark['verdict']}. {mark['reason']}", *(f"    proof  {x[:300]}" for x in mark["proof"])]
    return [*lines, ""]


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
