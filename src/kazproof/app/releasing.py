"""Compare the present state, or a frozen one, with an earlier state that somebody approved. Nothing is written."""
from __future__ import annotations

from contextlib import nullcontext
from pathlib import Path
from typing import Any

from ..domain import records as r
from ..domain.errors import Conflict, InvalidInput
from ..domain.wire import utc_text
from ..project import load_project
from ..storage.store import Clock, Store, system_clock
from . import differing, gating
from .baselines import APPROVED, AUDIT, frozen_states, pick, rank, told
from .outcome import Outcome, count
from .projecting import Projection
from .reporting import frozen, newest
from .workspace import open_store


def _yardstick(store: Store, wanted: str) -> r.Baseline:
    """An approval that ended or was taken back measures nothing. The state below it can still be named."""
    found = pick(store, wanted)
    standing = rank(store, found, utc_text(store.clock()))
    if standing in ("expired", "revoked"):
        why = f"was taken back by {found.revoked_by}: {found.reason}" if standing == "revoked" else f"ended on {found.expires_at}"
        raise Conflict(f"{found.id} {why}. Approve a state again, or name one with --with, such as {found.parent}")
    return found


def _position(store: Store, item: r.Baseline) -> int:
    return next(n for n, x in enumerate(frozen_states(store)) if x.manifest == item.manifest)


def compare(config: Path, ident: str | None = None, *, earlier: str = APPROVED, gate_only: bool = False, limit: int | None = None, state_dir: Path | None = None, clock: Clock = system_clock) -> Outcome:
    if limit is not None and not 1 <= limit <= 100:
        raise InvalidInput("--limit expects a number from 1 to 100")
    project = load_project(config, state_dir=state_dir)
    with open_store(project, clock=clock) as store:
        before = _yardstick(store, earlier)
        shown = pick(store, ident) if ident else None
        if shown is not None and _position(store, shown) < _position(store, before):
            raise InvalidInput(f"{shown.id} is older than {before.id}, so nothing in it can be new")
        with (frozen(store, shown) if shown else nullcontext(newest(store, project))) as frame, frozen(store, before) as past:
            whole, remembered = Projection(frame, past).report(), differing.remembered(past)
        standing = rank(store, before, utc_text(store.clock()))
        about = told(store, before)
    fresh = differing.different(whole, remembered)
    gaps = [x for x in whole.open if x.kind == "gap"]
    gate = gating.judge(project.gate, differing.introduced(fresh, remembered), fresh.open, None, complete=not gaps)
    accepted = {s: n for s in r.SEVERITIES if (n := sum(f.status == "accepted" and f.severity == s for f in whole.findings))}
    result: dict[str, Any] = {
        "later": {"id": shown.id if shown else None, "moment": whole.moment}, "earlier": {"id": before.id, "label": before.label, "standing": standing, "created_at": before.created_at, "complete": remembered.complete, "unread": remembered.unread},
        **differing.wire(whole, fresh, {}), "accepted": accepted, "gate": gate}
    short = differing.cut(result, differing.LISTS, limit)
    lines = [f"Compared {shown.id if shown else 'the last evaluation'} with {before.id}" + (f" ({about})" if before.label != AUDIT else ", which nobody approved"), *([] if remembered.complete else ["The earlier state had sources with gaps, so something new may be old"]),
             *([f"In the earlier state {count(remembered.unread, 'document')} {'was' if remembered.unread == 1 else 'were'} not read or only in part, so something new there may be old"] if remembered.unread else []), "",
             *differing.lines(short, False, "No longer outstanding"), f"Outstanding in both: {differing.counts(result['existing'])}", *([f"Accepted: {differing.counts(accepted)}"] if accepted else []), *differing.shortened(short), *gating.lines(gate, config.name, gate_only),
             *(f"Incomplete: {x.spot.source} {x.spot.path} {x.reason}".replace("  ", " ") for x in gaps[:differing.SHOWN])]
    return Outcome("baseline compare", short, lines, "findings" if gating.fails(gate, differing.weighty(fresh), gate_only) else "ok", completeness="partial" if gaps else "complete",
                   diagnostics=[{"source": x.spot.source, "subject": x.spot.path, "reason": x.detail, "detail": x.reason} for x in gaps])
