"""Record that a correction was applied, and let somebody independent verify it. Only that closes findings, and only all of a cause together."""
from __future__ import annotations

from collections import Counter
from collections.abc import Collection, Iterable, Mapping
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

from .. import __version__
from ..domain import records as r
from ..domain.errors import Conflict, IntegrityError, InvalidInput, NotFound
from ..domain.people import person
from ..domain.wire import canonical, utc_text
from ..evidence.assess import ENGINE
from ..evidence.links import PAIRED
from ..evidence.resolve import wording
from ..evidence.stated import METHOD
from ..extract.text import squash
from ..project import Project, load_project
from ..review.edits import LOCAL, Place, whole
from ..storage.store import Clock, Store, system_clock
from . import present, proving
from .capture import completeness, dated, take, view_of
from .comparing import at, row
from .fixing import moved
from .following import Captures, last_evaluation
from .grouping import active, agreed, editors, fixes, given, newest, put, settle
from .observing import follow
from .outcome import Outcome, count
from .policy import moment_of
from .proving import DONE, TOLD, WAITING, Spot
from .rehearsing import restate, reworded
from .reviewing import drop
from .tracing import title
from .workspace import open_store

FORMAT = "kazproof-verification"
SHOWN = 20
GOES_ON = ("approved", "applied", "awaiting_verification")
MANY = {"is": "are", "was": "were", "has": "have", "needs": "need", "rests": "rest"}


@dataclass
class Examined:
    """What a new look at all places of a cause found."""

    cause: r.Cause
    spots: list[Spot]
    reports: list[dict[str, Any]]
    followers: list[r.Finding] = field(default_factory=list)  # published pages and versions that were added, because they have to follow
    unpublished: list[r.Finding] = field(default_factory=list)  # pages of a site that belong to another cause and still show other words
    others: list[r.Finding] = field(default_factory=list)  # findings of the same kind that nobody added to the cause
    brought: list[r.Finding] = field(default_factory=list)  # new mistakes on the corrected pages
    disagreeing: list[r.Comparison] = field(default_factory=list)  # other documents that contradict the new words

    @property
    def states(self) -> dict[str, int]:
        return {s: n for s in TOLD if (n := sum(x.state == s for x in self.spots))}

    @property
    def failed(self) -> bool:
        return bool(self.brought) or any(s.state == "wrong" for s in self.spots)

    @property
    def open(self) -> bool:
        """Whether something else than the places themselves is left."""
        return bool(self.unpublished or self.others or self.disagreeing)

    def at(self, *states: str) -> tuple[str, ...]:
        return tuple(sorted({s.occurrence for s in self.spots if s.state in states}))


def _named(store: Store, ident: str) -> tuple[r.Cause, r.Remediation | None]:
    """A cause with its newest correction, given by the ID of either."""
    record = newest(store, ident)
    if record.kind == "remediation" and record.status == "verified":
        raise Conflict(f"{ident} is verified")
    cause = agreed(active(store, record.cause if record.kind == "remediation" else ident))
    if record.kind == "remediation":
        return cause, record
    return cause, next((f for f in fixes(store, cause.id) if f.status not in ("rejected", "verified")), store.find(r.make_id("remediation", cause.id)))


def _moment(store: Store, project: Project, as_of: str | None, clock: Clock) -> str:
    """The time of the last evaluation, so that the verification does not answer for another one."""
    last = last_evaluation(store)
    return last["moment"] if as_of is None else moment_of(project, as_of, clock)


# Looking again ---------------------------------------------------------------------------------------------------

def _restated(store: Store, project: Project, found: Iterable[Spot], edits: Mapping[str, r.Edit], *, actor: str) -> None:
    """A statement of an earlier audit does not read its page. Record the words that stand at its place now."""
    seen, today = Captures(store), present.newest(store)
    with store.change("claims", actor=actor, reason="Followed the corrected words") as change:
        for spot in found:
            before, now = store.get(spot.old.occurrence), store.get(spot.occurrence)
            claim, path = store.get(before.claim), before.locator.path or before.path
            never = before.snapshot is None  # KazProof never saw these words, for example because the earlier audit named no line.
            if before.method in (METHOD, *PAIRED) or never and claim.origin is None or now.state == "removed" or store.get(now.claim).text != claim.text or claim.origin is not None and claim.origin.namespace.startswith("authored:"):
                continue
            old, view = None if never else seen.then(before), seen.now(before.source)
            if claim.origin is not None and view is not None and (there := today.of(now)).near and (there.became == present.CHANGED and (never or before.status == "unresolved") or there.became == present.UNREAD):  # Corrected between that audit and the first look of KazProof, so no two captures differ.
                restate(store, change, Place(replace(now, locator=there.at), spot.finding, r.Edit(occurrence=before.id, decision=spot.old.ref, way="text", before=claim.text, after=there.text)), view)
                continue
            if view is None or old is None or path not in view.entries or view.entries[path].blob == old.entries[path].blob:
                continue
            known = edits.get(before.id)
            place = Place(replace(before, claim=now.claim), spot.finding, known if known and known.way == "text" else r.Edit(occurrence=before.id, decision=spot.old.ref, way="text", before=claim.text))
            if place.edit.after and restate(store, change, place, view) is not None:
                continue
            place = reworded(store, project, replace(place, edit=replace(place.edit, after="", value=None)), old, view)
            if place.edit.after:
                restate(store, change, place, view)


def _examined(store: Store, project: Project, moment: str, cause: r.Cause, edits: Mapping[str, r.Edit], names: Collection[str], *, actor: str) -> Examined:
    """Capture everything again, evaluate it and look at each place."""
    started = {e.decision for e in edits.values()}
    found = proving.spots(store, cause, started)
    if not found:
        raise Conflict(f"{cause.id} has no finding that waits for a correction")
    reports = take(store, project, project.sources, actor=actor)
    _restated(store, project, found, edits, actor=actor)
    follow(store, project, moment, actor=actor)
    late, elsewhere = proving.followers(store, found)
    if late:
        with store.change("group", actor=actor, reason="These pages have to follow the corrected words") as change:
            cause = put(change, replace(store.get(cause.id), members=(*cause.members, *(f.id for f in late))), late)
        found = [*found, *(s for s in proving.spots(store, cause, started) if s.finding.id in {f.id for f in late})]
    found = [replace(s, finding=store.get(s.finding.id)) for s in found]
    proving.judge(store, project, moment, found, editors=names)
    lost = {r.named_id("source", x["source"]) for x in reports if x["snapshot"] is None}
    for spot in found:
        if spot.state in DONE and (away := sorted(lost.intersection(spot.sources))):
            spot.state, spot.note = "unread", f"{', '.join(s.partition(':')[2] for s in away)} could not be read now."
    return Examined(store.get(cause.id), found, reports, late, elsewhere, proving.others(store, found), proving.brought(store, cause, found), proving.disagreeing(store, found))


# Applying --------------------------------------------------------------------------------------------------------

def _exact(store: Store, item: r.Remediation, spot: Spot) -> bool:
    """Whether a place shows what was approved for it."""
    edit = next((e for e in item.places if e.occurrence == spot.occurrence), None)
    if edit is None:
        return store.get(spot.occurrence).method in PAIRED  # A page that only has to follow has no words of its own.
    if edit.way == "text" and edit.after:
        return spot.state == "waits" or squash(edit.after) in (squash(store.get(store.get(spot.occurrence).claim).text), _said(store, spot))
    return edit.way == "publish"


def _said(store: Store, spot: Spot) -> str | None:
    """The exact words at a place, in the form in which a correction is written. The record of a cell or a list item also has the words that it depends on, and those have to be the same as before."""
    words, around = [], []
    for item in (store.get(spot.old.occurrence), store.get(spot.occurrence)):
        if item.status != "resolved" or item.snapshot is None or item.locator.start_byte is None:
            return None
        claim = store.get(item.claim).text
        try:
            words.append(squash(wording(view_of(store, store.get(item.snapshot)), item.locator, item.quote_digest)))
        except (InvalidInput, NotFound, IntegrityError, KeyError):
            return None  # Some documents may not be read any more.
        before, found, after = squash(claim).rpartition(words[-1])
        around.append((before, after) if found else None)
    return words[1] if around[0] is not None and around[0] == around[1] else None


def applied(config: Path, ident: str, *, summary: str = "", as_of: str | None = None, state_dir: Path | None = None, actor: str, clock: Clock = system_clock, permissions: Path | None = None) -> Outcome:
    """Look at the sources again after somebody changed them. Whoever wrote other words than the approved ones counts as an editor. A refusal leaves no trace."""
    project = load_project(config, state_dir=state_dir, permissions=permissions)
    with open_store(project, readonly=False, clock=clock) as store, store.together():
        cause, item = _named(store, ident)
        moment = _moment(store, project, as_of, clock)
        if item is not None and item.status == "proposed":
            raise Conflict(f"{item.id} is only proposed. Somebody else has to approve it with kazproof fix approve. If you wrote other words, reject it first")
        goes_on = item is not None and item.status in GOES_ON
        if not goes_on and cause.status != "confirmed":
            raise Conflict(f"{cause.id} is {cause.status}, confirm it first")
        found = _examined(store, project, moment, cause, {e.occurrence: e for e in item.places} if goes_on else {}, editors(store, item) | {person(actor)} if item else {person(actor)}, actor=actor)
        late = {f.id for f in found.followers}
        if all(s.state in ("waits", "same") or s.finding.id in late for s in found.spots):
            raise Conflict(f"no place of {cause.id} has changed since it was found wrong. Change the sources first, and publish a site before you capture it. If the finding was wrong, use kazproof review withdraw")
        waits = found.at(*WAITING, "wrong")
        before, after = proving.snapshots(store, found.spots)
        fields = dict(status="applied" if waits else "awaiting_verification", outstanding=waits, after=after, reason=_summed(found), verifier=None, checks=())
        if goes_on and all(_exact(store, item, s) for s in found.spots):
            item = replace(item, **fields)
        else:  # Other words than the approved ones have a new editor and no approval.
            places = [(s, store.get(s.old.occurrence)) for s in {s.occurrence: s for s in found.spots}.values()]
            item = r.Remediation(id=item.id if item else r.make_id("remediation", cause.id), rev=1, project=store.project, cause=cause.id, editor=actor, summary=summary.strip() or (item.summary if goes_on else cause.remedy),
                                 patch=item.patch if goes_on else None, before=item.before if goes_on else before, affected=tuple(o.ref for _, o in places), places=tuple(_edit(store, item if goes_on else None, s, o) for s, o in places), **fields)
        with store.change("fix", actor=actor, reason=item.summary[:300]) as change:
            item = change.save(item, again=True)
            moved(store, change, item, "applied", among=("open", "triaged", "proposed"), only={s.finding.id for s in found.spots if s.state not in ("waits", "same")})
        told = _row(store, item, found)
    lines = [f"{item.id}  {item.status}  by {item.editor}" + (f", approved by {item.approved_by}" if item.approved_by else ""), *_told(told)]
    lines += ["Record it again with kazproof fix applied when the other places have followed" if waits else "Nobody can verify it before that is settled" if found.failed or found.open else "Somebody who did not write it can verify it now with kazproof fix verify"]
    return dated(Outcome("fix applied", {"fix": told}, lines, "findings" if found.failed else "ok", completeness(found.reports), suppressed=_hidden(told)), found.reports)


def _edit(store: Store, known: r.Remediation | None, spot: Spot, before: r.Occurrence) -> r.Edit:
    """What a place got, in the words of the page."""
    planned = next((e for e in known.places if e.occurrence == spot.occurrence), None) if known else None
    now = store.get(spot.occurrence)
    local = store.get(now.source).connector in LOCAL
    said = "" if now.method in PAIRED else store.get(before.claim).text
    if now.method in PAIRED or spot.state in ("gone", *WAITING):
        return planned or r.Edit(occurrence=spot.occurrence, decision=spot.old.ref, way="text" if local and now.method != "site" else "publish", before=said, note=(spot.note or TOLD[spot.state])[:1000])
    claim = store.get(now.claim)
    if claim.text == said:
        return planned or r.Edit(occurrence=spot.occurrence, decision=spot.old.ref, way=spot.finding.owner if spot.finding.owner in ("product", "policy") else "text", before=said, note=spot.note[:1000])
    value = claim.predicate.value if claim.predicate else None
    return r.Edit(occurrence=spot.occurrence, decision=spot.old.ref, way="text", before=said, after=claim.text, value=whole(value) if hasattr(value, "to_integral_value") else value)


# Verifying -------------------------------------------------------------------------------------------------------

def _unrecorded(store: Store, item: r.Remediation, found: Iterable[Spot]) -> list[str]:
    """Places that somebody changed after the correction was recorded. Nobody has said who that was."""
    since, result = store.order(item.ref), []
    for spot in found:
        if spot.state not in ("wrong", "inspect", "review", *DONE) or store.get(spot.occurrence).method in PAIRED or _exact(store, item, spot):
            continue
        then = next((o for o in reversed(store.history(spot.occurrence)) if store.order(o.ref) <= since), None)
        if spot.state != "wrong" and spot.occurrence in item.outstanding or then is not None and store.get(then.claim).text != store.get(store.get(spot.occurrence).claim).text:
            result.append(title(store, spot.occurrence))
    return result


def verify(config: Path, ident: str, *, reason: str, inspected: Collection[str] = (), as_of: str | None = None, state_dir: Path | None = None, actor: str, clock: Clock = system_clock, permissions: Path | None = None) -> Outcome:
    """Judge the new state and the former one again. `inspected` names places that the verifier read because no rule can judge them. A refusal leaves no trace."""
    why = given(reason, "a verification")
    project = load_project(config, state_dir=state_dir, permissions=permissions)
    with open_store(project, readonly=False, clock=clock) as store, store.together():
        cause, item = _named(store, ident)
        moment = _moment(store, project, as_of, clock)
        if item is None or item.status not in ("applied", "awaiting_verification"):
            raise Conflict(f"{item.id} is {item.status}, nobody recorded that it was applied. Use kazproof fix applied" if item else f"nobody recorded a correction for {cause.id}. Use kazproof fix applied")
        names = editors(store, item)
        if person(actor) in names:
            raise Conflict(f"{actor} wrote a part of this correction, somebody else has to verify it")
        found = _examined(store, project, moment, cause, {e.occurrence: e for e in item.places}, names, actor=actor)
        if again := _unrecorded(store, item, found.spots):
            raise Conflict(f"{', '.join(again[:3])} changed after the correction was recorded. Whoever changed it records that with kazproof fix applied")
        proving.control(store, project, moment, found.spots, actor=actor)
        _inspected(found.spots, inspected)
        proving.untested(found.spots)
        eased = [f"{who} made the correction and lowered the severity of {f}. Somebody else has to set it with kazproof review triage" for f, who in proving.eased(store, cause, names)]
        done = not found.failed and not found.open and not eased and all(s.state in DONE for s in found.spots)
        item = _saved(store, item, found, "failed" if found.failed else "verified" if done else "", why, eased, actor=actor)
        told = {**_row(store, item, found), "eased": eased}
    lines = [f"{item.id}  {item.status}", *_told(told), *eased]
    lines += [f"{count(len({s.finding.id for s in found.spots}), 'finding')} closed. {_backed(found.spots)}" if done else "Nothing was closed"]
    whole_ = completeness(found.reports) if done or found.failed else "partial"
    return dated(Outcome("fix verify", {"fix": told, "verified": done}, lines, "findings" if found.failed else "ok", whole_, suppressed=_hidden(told)), found.reports)


def _inspected(found: Iterable[Spot], named: Collection[str]) -> None:
    """The verifier answers for these places. That cannot overrule what a rule says."""
    left = dict.fromkeys(named)
    for spot in found:
        if spot.occurrence not in left:
            continue
        left[spot.occurrence] = True
        if spot.state in ("inspect", "unread"):
            spot.state, spot.note, spot.verdict = "gone" if spot.state == "unread" else "right", f"The verifier read it. {spot.note}".strip(), "inspected"
        elif spot.state not in DONE:
            raise InvalidInput(f"{spot.occurrence} {TOLD[spot.state]}, reading it does not change that")
    if unknown := [i for i, seen in left.items() if not seen]:
        raise InvalidInput(f"{unknown[0]} is no place of this correction")


def _saved(store: Store, item: r.Remediation, found: Examined, verdict: str, why: str, eased: list[str], *, actor: str) -> r.Remediation:
    after, waits = proving.snapshots(store, found.spots)[1], found.at(*WAITING)
    reason = f"{why.rstrip('.')}. {_summed(found)}"
    if not verdict:
        with store.change("verify", actor=actor, reason=reason[:300]) as change:
            return change.save(replace(item, status="applied" if waits else "awaiting_verification", outstanding=waits, after=after, reason=reason))
    blob = store.blobs.put(canonical({"format": FORMAT, "schema": 1, "cause": found.cause.ref, "correction": item.ref, "places": [proving.told(store, s) for s in found.spots], "unpublished": [f.id for f in found.unpublished], "others": [f.id for f in found.others],
                                      "brought": [f.id for f in found.brought], "disagreeing": [c.id for c in found.disagreeing], "eased": eased}).encode("utf-8"))
    by_hand, told = sum(s.verdict == "inspected" for s in found.spots), Counter(s.witness for s in found.spots if s.witness)
    common = dict(rev=1, project=store.project, method="kazproof fix verify", performed_at=utc_text(store.clock()), environment=f"kazproof {__version__}, rules {ENGINE}", population=count(len(found.spots), "place"), artifact=blob)
    checked = [r.Receipt(id=r.make_id("receipt", item.id, item.rev + 1, "new"), name=f"New state of {item.id}", outcome="passed" if verdict == "verified" else "failed", revision=_revisions(store, after),
                         limitations=(f"The verifier read {count(by_hand, 'place')}, because no rule could judge {'it' if by_hand == 1 else 'them'}",) if by_hand else (), **common),
               r.Receipt(id=r.make_id("receipt", item.id, item.rev + 1, "former"), name=f"Former state of {item.id}", outcome="passed" if all(s.control == "contradicted" for s in found.spots) else "failed", revision=_revisions(store, proving.snapshots(store, found.spots)[0]),
                         limitations=(*(f"{who[0].upper()}{who[1:]} found the mistake at {count(n, 'place')}, and no rule repeated that" for who, n in sorted(told.items())),
                                      *([f"The evidence of {count(n, 'place')} stands elsewhere now, where the former state had nothing, so the former place was read"] if (n := sum(s.elsewhere for s in found.spots)) else [])), **common)]
    with store.change("verify", actor=actor, reason=reason[:300]) as change:
        for receipt in checked:
            change.save(receipt)
        item = change.save(replace(item, status=verdict, verifier=actor, after=after, outstanding=tuple(sorted({s.occurrence for s in found.spots if s.state not in DONE})), checks=tuple(x.id for x in checked), reason=reason))
        if verdict == "failed":
            moved(store, change, item, "triaged", among=("open", "proposed", "applied"))
        else:
            drop(store, change, [o for o in map(store.get, dict.fromkeys(s.occurrence for s in found.spots if s.state == "gone")) if o.state != "removed" and o.method not in PAIRED], actor=actor)
            settle(store, change, [change.save(replace(f, status="closed", reason=f"{actor} verified the correction by {item.editor}. {why}"[:1000])) for f in map(store.get, dict.fromkeys(s.finding.id for s in found.spots))])
    return item


def _revisions(store: Store, snapshots: Iterable[str]) -> str | None:
    return ", ".join(f"{s.source.partition(':')[2]}@{s.revision}" for s in map(store.get, snapshots)) or None


# Telling ---------------------------------------------------------------------------------------------------------

def _summed(found: Examined) -> str:
    """The places by what is true there, as the reason of a record."""
    parts = [f"{count(n, 'place')} {TOLD[s] if n == 1 else _plural(TOLD[s])}" for s, n in found.states.items()]
    parts += [f"{count(len(found.unpublished), 'finding about a published page belongs', 'findings about published pages belong')} to another cause and still has to be settled"] if found.unpublished else []
    parts += [f"{count(len(found.others), 'other finding has', 'other findings have')} the same cause"] if found.others else []
    parts += [f"{count(len(found.disagreeing), 'other document contradicts', 'other documents contradict')} the new words"] if found.disagreeing else []
    parts += [f"{count(len(found.brought), 'new mistake stands', 'new mistakes stand')} on the corrected pages"] if found.brought else []
    return ". ".join(parts) + "."


def _backed(found: Iterable[Spot]) -> str:
    """Who or what says that the former state was wrong."""
    told = Counter(s.witness for s in found)
    if not (heard := sorted((who, n) for who, n in told.items() if who)):
        return "The check finds the mistake in the former state of every place, and in none now"
    people = " and ".join(f"{who} at {count(n, 'place')}" for who, n in heard)
    return f"The mistake in the former state was found by {people}{' and by the check at the others' if told[''] else ''}. No rule could repeat that"


def _plural(told: str) -> str:
    first, _, rest = told.partition(" ")
    return f"{MANY.get(first, first)} {rest}".replace("no longer says", "no longer say").replace("still has", "still have").replace("and is still", "and are still")


def _brief(store: Store, finding: r.Finding) -> dict[str, Any]:
    return {"finding": finding.id, "title": finding.title, "reason": finding.actual or finding.reason, "owner": finding.owner, "places": [proving.where(store, store.get(d)) for d in finding.decisions]}


def _row(store: Store, item: r.Remediation, found: Examined) -> dict[str, Any]:
    disagreeing = [{"comparison": x["comparison"], "reason": x["reason"], "places": [at(s) for s in (x["governing"], x["other"]) if s]} for x in (row(store, c) for c in found.disagreeing)]
    return {"id": item.id, "revision": item.rev, "status": item.status, "cause": item.cause, "title": found.cause.title, "editor": item.editor, "editors": sorted(editors(store, item)), "approved_by": item.approved_by, "verifier": item.verifier,
            "summary": item.summary, "reason": item.reason, "before": list(item.before), "after": list(item.after), "outstanding": list(item.outstanding), "checks": list(item.checks), "states": found.states,
            "places": sorted((proving.told(store, s) for s in found.spots), key=lambda p: (p["place"], p["finding"], p["decision"])), "followers": [f.id for f in found.followers], "unpublished": [_brief(store, f) | {"cause": f.cause} for f in found.unpublished], "others": [_brief(store, f) for f in found.others], "brought": [_brief(store, f) for f in found.brought], "disagreeing": disagreeing}


def _told(told: Mapping[str, Any]) -> list[str]:
    order = {s: n for n, s in enumerate(x for x in ("wrong", *TOLD) if x not in DONE)}
    lines = [f"  {told['title'][:160]}", count(len(told["places"]), "place")]
    for place in sorted(told["places"], key=lambda p: order.get(p["state"], len(order)))[:SHOWN]:
        lines.append(f"  {place['place']}  {TOLD[place['state']]}")
        lines += [f"    {place['note'][:300]}"] if place["note"] and place["state"] not in DONE else []
        lines += [f"    {place['occurrence']}"] if place["state"] in ("inspect", "unread") else []
    if len(told["places"]) > SHOWN:
        lines.append(f"  and {len(told['places']) - SHOWN} more")
    if told["followers"]:
        lines += [f"{count(len(told['followers']), 'finding')} about pages that have to follow now {'belongs' if len(told['followers']) == 1 else 'belong'} to the cause"]
    if told["unpublished"]:
        lines += ["Readers still get other words. Publish these pages, and capture them again", *(f"  {x['cause']}  {', '.join(x['places'][:3])}  {x['reason'][:200]}" for x in told["unpublished"][:SHOWN])]
    if told["others"]:
        lines += ["The same cause, but not a part of it. Add them with kazproof group join", *(f"  {x['finding']}  {', '.join(x['places'][:3])}" for x in told["others"][:SHOWN])]
    if told["disagreeing"]:
        lines += ["Other documents contradict the new words. Correct them, or decide with kazproof review dismiss", *(f"  {x['comparison']}  {', '.join(x['places'])}  {x['reason'][:200]}" for x in told["disagreeing"][:SHOWN])]
    if told["brought"]:
        lines += ["New mistakes on the corrected pages", *(f"  {', '.join(x['places'][:3])}  {x['title'][:160]}  {x['reason'][:200]}" for x in told["brought"][:SHOWN])]
    return lines


def _hidden(told: Mapping[str, Any]) -> int:
    return sum(max(0, len(told[k]) - SHOWN) for k in ("places", "unpublished", "others", "disagreeing", "brought"))
