"""Freeze, verify and list baselines."""
from __future__ import annotations

from collections.abc import Iterable, Iterator, Mapping
from datetime import datetime
from pathlib import Path
from typing import Any

from ..domain import records as r
from ..domain.errors import InvalidInput, NotFound
from ..domain.wire import plain, utc_text
from ..evidence import judged
from ..evidence.assess import ENGINE, Assessor
from ..evidence.held import evaluations
from ..evidence.links import decisions as current_decisions
from ..evidence.links import proofs
from ..evidence.comparisons import spec_from
from ..observe import baseline
from ..project import Rule, load_project
from ..sources import select
from ..storage.store import Clock, Store, system_clock
from . import comparing, extracting, surface
from .auditing import ensure, exemption, inputs, moment_of, rule_wire, standing, stands
from .capture import UNREAD, current_view, too_old, unread, view_of
from .outcome import Outcome, count, table
from .pairing import examined
from .workspace import open_store

SHOWN = 20
AUDIT, APPROVED = "audit", "approved"  # the label of a frozen state, and the word for the approval that counts now


# Which state counts ----------------------------------------------------------------------------------------------

def frozen_states(store: Store) -> list[r.Baseline]:
    """Each state once, oldest first. An approval is another record about one of them."""
    return [b for b in map(store.get, store.recorded("baseline")) if b.label == AUDIT]


def newest(store: Store) -> r.Baseline | None:
    return found[-1] if (found := frozen_states(store)) else None


def state_of(store: Store, item: r.Baseline) -> r.Baseline:
    """The record of the frozen state itself, which knows who froze it and when."""
    return store.get(r.make_id("baseline", AUDIT, item.manifest))


def approvals(store: Store) -> list[r.Baseline]:
    """Approvals that nobody took back, newest first. The first one counts, also if it has expired."""
    found = [b for b in map(store.get, store.recorded("baseline")) if b.label != AUDIT and b.revoked_at is None]
    return sorted(found, key=lambda b: (b.created_at, store.order(b.ref)), reverse=True)


def rank(store: Store, item: r.Baseline, now: str | None = None) -> str:
    """What an approval is worth. Without a time nothing expires, because a frozen report must not change with the clock."""
    if item.label == AUDIT:
        return ""
    if item.revoked_at is not None:
        return "revoked"
    if approvals(store)[0].id != item.id:
        return "superseded"
    return "expired" if now is not None and item.expires_at and item.expires_at <= now else "current"


def pick(store: Store, ident: str | None) -> r.Baseline:
    if ident == APPROVED:
        if not (known := approvals(store)):
            raise NotFound("no baseline is approved, use kazproof baseline promote")
        return known[0]
    found = store.get(ident) if ident else newest(store)
    if found is None:
        raise NotFound("this workspace has no baseline, run kazproof baseline freeze first")
    if found.kind != "baseline":
        raise InvalidInput(f"{ident} is a {found.kind}, not a baseline")
    return found


def unreviewed(store: Store, sources: Iterator[r.SourceRecord], described: Iterable[Mapping[str, Any]] = ()) -> Iterator[str]:
    """Pages of a publication or translation that nobody reviewed and whose statements are not recorded one by one either."""
    compared, own = examined(store), {r.named_id("source", x["rendered"]): x["own"] for x in described if "own" in x}
    pages = [c for c in store.heads("coverage") if c.status == "checked"]
    checked = {(c.source, c.path) for c in pages if c.method != extracting.METHOD_COVERAGE}
    read = {(c.source, c.path): c.extra["blob"] for c in pages if c.method == extracting.METHOD_COVERAGE}
    for source in sources:
        if source.role not in ("publication", "translation"):
            continue
        view = current_view(store, source.id)
        if view is None:
            continue
        for path in view.entries:
            if (source.id, path) in compared or source.id in own and select.first(tuple(own[source.id]), path):
                continue  # Its text stands on a written page, and that page was compared with it.
            if view.is_document(path) and (source.id, path) not in checked and read.get((source.id, path), "") != view.entries[path].content:
                yield f"{source.name}/{path}"


def blockers(store: Store, basis: dict[str, Any], now: str, accepted: Iterable[r.Finding] = ()) -> list[dict[str, Any]]:
    """What a clean label would hide. An empty list is the only way to that label. `accepted` are findings that the label names itself."""
    named = {f.id for f in accepted}
    known = {r.split_ref(d)[0] for f in accepted for d in f.decisions}
    found: list[dict[str, Any]] = []
    decisions = current_decisions(store)
    decided = {r.split_ref(d.occurrence)[0] for d in decisions}
    occurrences = [o for o in store.heads("occurrence") if o.state != "removed"]
    add = lambda items, reason: found.extend(baseline.count_by(items, reason))  # noqa: E731
    add((f.id for f in store.heads("finding") if f.status not in ("closed", "withdrawn") and f.id not in named), "findings that are not closed")
    add((d.id for d in decisions if d.verdict in ("contradicted", "conflict") and d.id not in known), "statements that are contradicted or in conflict")
    add((d.id for d in decisions if d.verdict in ("insufficient", "partial")), "statements without a full decision")
    add((d.id for d in decisions if d.basis == "imported"), "imported decisions that were not verified here")
    add((d.id for d in decisions if d.expires_at and d.expires_at <= now), "decisions that expired")
    needless = exemption(store, basis["moment"])
    unknown, beside = set(store.lookup("disposition", "unclassified", kind="claim")), comparing.beside(store)
    claim = lambda o: r.split_ref(o.claim)[0]  # noqa: E731
    add((o.id for o in occurrences if o.id not in decided and claim(o) not in unknown and not needless(o) and o.id not in beside), "statements without evidence")
    add((o.id for o in occurrences if o.id not in decided and not needless(o) and stands(beside, o.id) == "agrees"), "statements that agree with a document that decides, not confirmed")
    add((o.id for o in occurrences if o.id not in decided and claim(o) in unknown), "statements that nobody classified")
    add((o.id for o in occurrences if o.status != "resolved"), "statements without an exact place")
    add((e.id for e in proofs(store) if e.status not in ("resolved", "moved")), "evidence that could not be located")
    add((p.id for p in store.heads("packet") if p.status in ("open", "claimed")), "changes that wait for a review")
    add((c.id for c in comparing.work(store)), "differences, figures or dates in documents that nobody reviewed")
    pages = [c for c in store.heads("coverage") if c.status != "checked" and c.method not in (surface.METHOD, UNREAD) and not (c.method == extracting.METHOD_COVERAGE and c.status == "not_inspected")]
    add((c.path for c in pages), "pages with an incomplete review")
    add(unreviewed(store, store.heads("source"), basis.get("pairs", ())), "pages that nobody reviewed")
    texts = [s.id for s in store.heads("source") if s.role in extracting.ROLES and basis["snapshots"].get(s.name)]
    add((f"{x['source']}/{x['path']}" for x in extracting.unknown_files(store, texts)), "files of an unknown format that nobody looked at, save them in another one or leave them out with exclude")
    add(surface.gaps(store), "public names that no document describes")
    add((c.extra["name"] for c in surface.recorded(store) if c.inaccessible), "programs or registries that were not read completely")
    add((name for name, ident in basis["snapshots"].items() if ident is None), "sources without a snapshot")
    add((name for name in basis["snapshots"] if unread(store, r.named_id("source", name))), "sources that could not be read when they were last asked for")
    add((name for name, ident in basis["snapshots"].items() if ident and store.get(ident).completeness != "complete"), "sources with gaps")
    sites = {name: (store.get(ident), days) for name, days in basis.get("max_ages", {}).items() if (ident := basis["snapshots"].get(name))}
    add((name for name, (snapshot, days) in sites.items() if too_old(store, snapshot, days, datetime.fromisoformat(now))), "published sites whose last capture is too old")
    if not decisions:
        found.append({"reason": "no statement was decided", "count": 1, "examples": []})
    return found


def describe(store: Store, item: r.Baseline) -> dict[str, Any]:
    rows = {**plain(item), "ref": item.ref, "standing": rank(store, item, utc_text(store.clock()))}
    if store.from_before(f"{item.id}@1"):  # They would tell how much rests on documents that may not be read any more.
        return {**{k: v for k, v in rows.items() if k not in ("open_findings", "unknowns", "left_open", "judged")}, "withheld": True}
    return rows


def told(store: Store, item: r.Baseline) -> str:
    """One line about an approval, or nothing about a state that nobody approved."""
    if item.label == AUDIT:
        return ""
    standing = rank(store, item, utc_text(store.clock()))
    ends = f", {'ended' if standing == 'expired' else 'until'} {item.expires_at}" if item.expires_at else ""
    ends += f", with {count(item.judged, 'verdict')} of the AI judge in it" if item.judged else ""
    taken = f", taken back by {item.revoked_by} on {item.revoked_at[:10]}: {item.reason}" if item.revoked_at else ""
    return f"{item.label}, {standing}, approved by {item.approved_by} on {item.created_at[:10]}{ends}{taken}"


def keep(store: Store, project: Project, moment: str, *, reason: str = "", actor: str) -> tuple[r.Baseline, dict[str, Any], bool]:
    """Freeze the present state. Returns its record, what it rests on and whether it is a new one."""
    ensure(store, project, moment, actor=actor)
    basis = inputs(store, project, moment)
    # The event number of the statements is a local detail. The members already name every statement.
    basis.pop("statements")
    if ages := {s.id: s.max_age_days for s in project.sources if s.ages}:
        basis["max_ages"] = ages
    manifest = baseline.freeze(store, basis, [rule_wire(x) for x in project.rules])
    ident = r.make_id("baseline", "audit", manifest)
    if (found := store.find(ident)) is not None:
        return found, basis, False
    state = standing(store)
    parent = newest(store)
    record = r.Baseline(id=ident, rev=1, project=store.project, label="audit", manifest=manifest, engine=basis["engine"],
                        snapshots=tuple(sorted(i for i in basis["snapshots"].values() if i)), policy=basis["policy"],
                        created_at=utc_text(store.clock()), parent=parent.id if parent else None, reason=reason,
                        open_findings=sum(n for k, n in state["findings"].items() if k not in r.CLOSED), frozen_by=actor,
                        unknowns=state["verdicts"].get("insufficient", 0) + state["verdicts"].get("partial", 0) + state["unlinked"] + state["agreeing"],
                        judged=judged.verdicts(store))
    with store.change("baseline", actor=actor, reason=reason or "Froze the audit state") as change:
        return change.save(record), basis, True


def freeze(config: Path, *, as_of: str | None = None, reason: str = "", state_dir: Path | None = None,
           actor: str = "operator", clock: Clock = system_clock) -> Outcome:
    project = load_project(config, state_dir=state_dir)
    moment = moment_of(project, as_of, clock)
    with open_store(project, readonly=False, clock=clock) as store:
        found, basis, created = keep(store, project, moment, reason=reason, actor=actor)
        open_items = blockers(store, basis, utc_text(store.clock()))
        members, shown = baseline.counts(store, baseline.open_manifest(store, found.manifest)), describe(store, found)
    lines = [f"{'Froze' if created else 'Unchanged,'} {found.id}", *table([("label", found.label), ("manifest", found.manifest), *members.items(), *([("judged by AI", found.judged)] if found.judged else [])]),
             f"{count(len(open_items), 'reason')} {'prevents' if len(open_items) == 1 else 'prevent'} a clean label. Run kazproof baseline verify to see them." if open_items else "Nothing prevents a clean label."]
    return Outcome("baseline freeze", {"baseline": shown, "created": created, "members": members, "blockers": open_items}, lines)


def replay(store: Store, frozen: baseline.Frozen) -> list[str]:
    """Decide every frozen statement again from the frozen content. No cache and no source access."""
    found = []
    rules = [Rule(**{**x, "authority": tuple(x["authority"]), "targets": tuple(x["targets"])}) for x in frozen.rules]
    with baseline.reopen(store, frozen) as past:
        current = frozen.basis["snapshots"]
        names = {r.named_id("source", name): ident for name, ident in current.items()}
        waiting = {i for p in past.heads("packet") if p.status in ("open", "claimed") for i in p.items}
        worker = Assessor(past, (), rules, frozen.basis["moment"], older=lambda ident: view_of(past, past.get(ident)),
                          current=lambda source: view_of(past, past.get(names[source])) if names.get(source) else None,
                          looked={k: v for k, v in names.items() if v}, max_age=frozen.basis.get("max_age_days"),
                          pairs=[spec_from(x) for x in frozen.basis.get("pairs", ())], judge=frozen.basis.get("judge", True), runs=evaluations(store))
        for occurrence in past.heads("occurrence"):
            for item in worker.assess(occurrence.id):
                if item.decision is None or past.withheld and past.find(item.decision.id) is None:
                    continue  # An answer that rests on something that may not be read any more cannot be repeated.
                if item.state in ("stale", "gone") and item.decision.ref in waiting:
                    continue  # The baseline already says that this decision lost its evidence.
                if frozen.engine == ENGINE and item.state != "fresh":
                    found.append(f"{item.decision.id}: {item.state}, {'; '.join(item.reasons) or 'not decided in the baseline'}")
                elif item.decision.method == "structured" and item.ruling and item.ruling.verdict != past.get(item.decision.id).verdict:
                    found.append(f"{item.decision.id}: {past.get(item.decision.id).verdict} is now {item.ruling.verdict}")
    return found


def verify(config: Path, ident: str | None = None, *, state_dir: Path | None = None, clock: Clock = system_clock) -> Outcome:
    project = load_project(config, state_dir=state_dir)
    with open_store(project, clock=clock) as store:
        item = pick(store, ident)
        frozen = baseline.open_manifest(store, item.manifest)
        problems = baseline.differences(store, frozen)
        if item.id != r.make_id("baseline", item.label, item.manifest):
            problems.append("the baseline ID does not match its manifest")
        changed = replay(store, frozen) if not problems else []
        open_items = []
        if not problems:
            with baseline.reopen(store, frozen) as past:
                open_items = blockers(past, frozen.basis, utc_text(store.clock()))
        members, about, words, partly = sum(baseline.counts(store, frozen).values()), describe(store, item), told(store, item), store.from_before(f"{item.id}@1")
    sound = not problems and not changed
    lines = [f"{item.id}  {item.label}  {'verified' if sound else 'FAILED'}", *([words] if words else []), *table([("members", members), ("modified", len(problems)),
                                                                                   ("decided differently", len(changed))])]
    lines += [f"  {x}" for x in (problems + changed)[:SHOWN]]
    lines += [f"open: {b['count']} {b['reason']}" for b in open_items]
    if partly:
        lines.append("A part of it rests on documents that may not be read any more. Nothing in it was modified, but that part was not decided again" if sound else "A part of it rests on documents that may not be read any more")
    return Outcome("baseline verify", {"baseline": about, "verified": sound, "problems": problems, "changed": changed,
                                       "blockers": open_items}, lines, "ok" if sound else "findings", "partial" if partly else "complete",
                   suppressed=max(0, len(problems) + len(changed) - SHOWN))


def listing(config: Path, *, state_dir: Path | None = None, clock: Clock = system_clock) -> Outcome:
    project = load_project(config, state_dir=state_dir)
    with open_store(project, clock=clock) as store:
        items = [store.get(ident) for ident in store.recorded("baseline")]
        lines = []
        for b in items:
            figures = "numbers are not shown, because some documents may not be read any more" if store.from_before(f"{b.id}@1") else f"{b.open_findings} open  {b.unknowns} unknown" + (f"  {len(b.exceptions)} accepted" if b.exceptions else "") + (f"  {b.judged} judged by AI" if b.judged else "")
            lines.append(f"{b.created_at}  {b.label:11} {b.id}  {figures}")
            lines += [f"  {told(store, b)}"] if b.label != AUDIT else []
        rows = [describe(store, b) for b in items]
    return Outcome("baseline list", {"baselines": rows}, lines or ["No baseline yet"])
