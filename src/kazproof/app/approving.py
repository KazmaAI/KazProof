"""Approve a frozen state under an honest label, and take an approval back. The state itself never changes."""
from __future__ import annotations

from collections.abc import Iterator
from dataclasses import replace
from pathlib import Path
from typing import Any

from ..domain import records as r
from ..domain.errors import Conflict, IntegrityError, InvalidInput, NotFound
from ..domain.people import same_person
from ..domain.wire import is_time, utc_text
from ..observe import baseline
from ..project import load_project
from ..storage.store import Clock, Store, system_clock
from .baselines import AUDIT, approvals, blockers, describe, pick, replay, state_of, told
from .outcome import Outcome
from .workspace import open_store

LABELS = ("clean", "exceptions", "provisional")


# Who may approve -------------------------------------------------------------------------------------------------

def _known(store: Store, item: r.Baseline) -> dict[str, int]:
    """Corrections that an earlier approval already covered, with their revision. Another person answered for them then."""
    for earlier in approvals(store):
        if earlier.label != "provisional" and earlier.manifest != item.manifest:
            return {ident: rev for ident, kind, rev, _ in baseline.open_manifest(store, earlier.manifest).listed(store) if kind == "remediation"}
    return {}


def involved(store: Store, past: Store, item: r.Baseline, accepted: list[r.Finding]) -> Iterator[tuple[str, str]]:
    """People whose own work the approval would cover, with what they did."""
    yield item.frozen_by or store.author(f"{item.id}@1"), "froze this baseline"
    known = _known(store, item)
    for fix in past.heads("remediation"):
        for old in past.history(fix.id):
            if old.rev > known.get(fix.id, 0):
                yield old.editor, f"worked on {fix.id}"
    for finding in accepted:
        before = None
        for old in past.history(finding.id):
            if old.status == "accepted" and (before is None or (before.status, before.reason, before.extra) != (old.status, old.reason, old.extra)):
                yield past.author(old.ref), f"accepted {finding.id}"
            before = old


# Approving -------------------------------------------------------------------------------------------------------

def _ends(accepted: list[r.Finding], label: str, until: str | None, now: str) -> str | None:
    """No label with something open lasts for ever, and none outlasts its exceptions."""
    if label == "clean":
        if until is not None:
            raise InvalidInput("a clean label says that nothing was open, so it has no end. --until belongs to the other labels")
        return None
    if until is not None and (not is_time(until) or until <= now):
        raise InvalidInput("--until expects a UTC time in the future such as 2027-07-01T00:00:00Z")
    first = min((f.extra["until"] for f in accepted), default=None)
    if until is None and label == "provisional":
        raise InvalidInput("a provisional label needs --until, so that somebody looks at it again")
    if until is not None and first is not None and until > first:
        raise InvalidInput(f"an accepted finding ends on {first}, the label cannot last longer")
    return until or first


def promote(config: Path, ident: str | None, *, approver: str, label: str = "clean", until: str | None = None, reason: str = "", state_dir: Path | None = None,
            clock: Clock = system_clock) -> Outcome:
    """Give a verified baseline a label. The label names everything that it leaves open."""
    project, approver, reason = load_project(config, state_dir=state_dir), approver.strip(), reason.strip()
    if label not in LABELS:
        raise InvalidInput(f"choose one of the labels {', '.join(LABELS)}")
    if label == "provisional" and not reason:
        raise InvalidInput("a provisional label needs --reason, because something is still open")
    with open_store(project, readonly=False, clock=clock) as store:
        now = utc_text(store.clock())
        item = state_of(store, pick(store, ident))
        if store.from_before(f"{item.id}@1"):
            raise Conflict("a part of this baseline rests on documents that may not be read any more, so nobody can answer for all of it. Evaluate and freeze again")
        frozen = baseline.open_manifest(store, item.manifest)
        if problems := baseline.differences(store, frozen) or replay(store, frozen):
            raise Conflict(f"the baseline cannot be verified: {problems[0]}")
        with baseline.reopen(store, frozen) as past:
            agreed = [f for f in map(past.get, past.lookup("status", "accepted", kind="finding")) if ((f.extra or {}).get("until") or "") > now]
            accepted = sorted(agreed, key=lambda f: f.id) if label != "clean" else []
            for name, act in involved(store, past, item, accepted):
                if same_person(name, approver):
                    raise Conflict(f"{approver} {act}, another person has to approve")
            open_items = blockers(past, frozen.basis, now, accepted)
        ends = _ends(accepted, label, until, now)
        if label == "exceptions" and not accepted:
            raise Conflict("this baseline has no accepted finding that still counts. Use kazproof review triage --status accepted for each exception, and freeze again")
        if open_items and label != "provisional":
            what = "A clean label needs all of this resolved" if label == "clean" else "Accepted findings are the only thing that this label can leave open"
            return Outcome("baseline promote", {"promoted": False, "blockers": open_items}, [f"Not promoted. {what}:", *(f"  {b['count']} {b['reason']}" for b in open_items)], "findings")
        record = r.Baseline(id=r.make_id("baseline", label, item.manifest), rev=1, project=store.project, label=label, manifest=item.manifest, snapshots=item.snapshots, engine=item.engine, policy=item.policy,
                            created_at=now, parent=item.id, open_findings=item.open_findings if label == "provisional" else 0, unknowns=item.unknowns if label == "provisional" else 0,
                            judged=item.judged, exceptions=tuple(f.id for f in accepted), approved_by=approver, expires_at=ends, reason=reason,
                            left_open=tuple(r.Remainder(b["reason"], b["count"]) for b in open_items))
        found, standing = store.find(record.id), approvals(store)
        if found is None or not standing or standing[0].id != found.id or found.expires_at != ends:
            with store.change("promote", actor=approver, reason=reason or f"Approved a baseline as {label}") as change:
                found = change.save(record)
        about, words = describe(store, found), told(store, found)
    return Outcome("baseline promote", {"promoted": True, "baseline": about, "blockers": open_items},
                   [f"{found.id}  {words}", *(f"  accepted: {f.title[:160]}, until {f.extra['until']}" for f in accepted), *(f"  open: {b['count']} {b['reason']}" for b in open_items)])


# Taking an approval back -----------------------------------------------------------------------------------------

def _damage(store: Store, item: r.Baseline) -> list[str]:
    """What is wrong with a state. The wrong approval is taken back all the same."""
    try:
        return baseline.differences(store, baseline.open_manifest(store, item.manifest))
    except (IntegrityError, NotFound) as error:
        return [str(error)]


def rollback(config: Path, ident: str | None = None, *, reason: str, actor: str, state_dir: Path | None = None, clock: Clock = system_clock) -> Outcome:
    """The approval before counts again. Statements, findings, decisions and pages stay as they are."""
    project = load_project(config, state_dir=state_dir)
    if not reason.strip():
        raise InvalidInput("a rollback needs a reason")
    with open_store(project, readonly=False, clock=clock) as store:
        known = approvals(store)
        if not known:
            raise Conflict("no baseline is approved, so there is nothing to take back")
        place = 1
        if ident is not None:
            target = pick(store, ident)
            if target.label == AUDIT:
                raise InvalidInput(f"{target.id} is a frozen state and no approval. kazproof baseline list shows the approvals")
            if target.revoked_at is not None:
                raise Conflict(f"{target.id} was taken back, use kazproof baseline promote to approve it again")
            place = next(n for n, b in enumerate(known) if b.id == target.id)
            if not place:
                raise Conflict(f"{target.id} is the approval that counts now")
        now = utc_text(store.clock())
        with store.change("rollback", actor=actor, reason=reason.strip()) as change:
            gone = [change.save(replace(b, reason=reason.strip(), revoked_by=actor.strip(), revoked_at=now)) for b in known[:place]]
        left = approvals(store)
        current = left[0] if left else None
        problems = _damage(store, current) if current else []
        lines = [*(f"Took back {b.id}, {b.label}, approved by {b.approved_by} on {b.created_at[:10]}" for b in gone), f"Now counts {current.id}  {told(store, current)}" if current else "No baseline is approved now",
                 *([f"It cannot be used: {problems[0]}"] if problems else [])]
        result: dict[str, Any] = {"revoked": [describe(store, b) for b in gone], "current": describe(store, current) if current else None, "problems": problems}
    return Outcome("baseline rollback", result, lines, "findings" if problems else "ok")
