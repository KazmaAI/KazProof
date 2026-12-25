"""People decide which findings one correction settles together, and who has to act. No finding is closed here."""
from __future__ import annotations

from collections import Counter
from collections.abc import Callable, Iterable
from dataclasses import replace
from pathlib import Path
from typing import Any

from ..domain import records as r
from ..domain.errors import Conflict, InvalidInput, NotFound
from ..domain.people import person, same_person
from ..domain.scope import Scope
from ..domain.wire import utc_text
from ..evidence import judged
from ..evidence.links import PAIRED
from ..project import load_project
from ..review import causes
from ..storage.store import Change, Clock, Store, system_clock
from . import present, settling
from .findings import decided
from .outcome import Outcome, count
from .tracing import title
from .workspace import open_store

SHOWN = 20
WORKING = ("proposed", "approved", "applied", "awaiting_verification", "failed", "reopened")  # corrections that somebody still works on


def fixes(store: Store, cause: str) -> list[r.Remediation]:
    return store.referrers(cause, kind="remediation", role="cause")


def editors(store: Store, item: r.Remediation) -> set[str]:
    """Everybody who wrote a part of the correction since it was last verified."""
    names: set[str] = set()
    done = False
    for old in store.history(item.id):
        if old.status == "verified":
            names, done = set(), True
        elif not done or old.status != "reopened":  # Whoever wrote the former words did not make the mistake that is there now.
            names, done = names | {person(old.editor)}, False
    return names


def given(text: str, what: str) -> str:
    if not text.strip():
        raise InvalidInput(f"{what} needs a reason")
    return text.strip()


def newest(store: Store, ident: str) -> r.Record:
    """The record as it is now. Whoever names an earlier revision would decide about something that was replaced, and bring it back."""
    record = store.get(ident)
    if (now := store.get(record.id)).rev != record.rev:
        raise Conflict(f"{ident} is an earlier revision, look at {now.ref} first")
    return now


def active(store: Store, ident: str) -> r.Cause:
    record = store.find(ident)
    if record is None and any(p.id == ident for p in causes.proposals(store)):
        raise Conflict(f"nobody has confirmed {ident} yet. Use kazproof group confirm first")
    record = newest(store, ident)
    if record.kind != "cause":
        raise InvalidInput(f"name a cause, {ident} is a {record.kind}")
    if record.status not in causes.ACTIVE:
        raise Conflict(f"{ident} is {record.status} and cannot change any more. {record.reason}".strip())
    return record


def agreed(cause: r.Cause) -> r.Cause:
    if cause.status == "disputed":
        raise Conflict(f"{cause.id} is disputed. Somebody who took no part has to decide with kazproof group assign first")
    return cause


def _neutral(cause: r.Cause, actor: str) -> r.Cause:
    if cause.status == "disputed" and any(same_person(p.actor, actor) for p in cause.positions):
        raise Conflict(f"{actor} took part in the dispute, somebody else has to decide")
    return cause


def _idle(store: Store, cause: r.Cause) -> None:
    if busy := [f for f in fixes(store, cause.id) if f.status in WORKING]:
        raise Conflict(f"{busy[0].id} is {busy[0].status} for {cause.id}, reject or verify it first")


def _findings(store: Store, idents: Iterable[str]) -> list[r.Finding]:
    found = []
    for ident in dict.fromkeys(idents):
        record = newest(store, ident)
        if record.kind != "finding":
            raise InvalidInput(f"name findings, {ident} is a {record.kind}")
        found.append(record)
    return found


def _free(found: list[r.Finding]) -> list[r.Finding]:
    for item in found:
        if item.cause is not None:
            raise Conflict(f"{item.id} belongs to {item.cause}, split or withdraw that one first")
        if item.status in r.CLOSED:
            raise Conflict(f"{item.id} is {item.status}")
    return found


def _shared(scopes: Iterable[Scope]) -> Scope:
    """The case that all of them name. A cause of several cases names none."""
    first, *others = scopes
    return first if all(s == first for s in others) else Scope()


def put(change: Change, cause: r.Cause, members: Iterable[r.Finding], owner: r.Owner | None = None) -> r.Cause:
    """Findings follow their cause. An owner that a person names applies to all of them."""
    saved = change.save(cause)
    for found in members:
        if owner and found.status not in r.CLOSED:
            found = decided(found, owner=owner)
        change.save(replace(found, cause=saved.id, status="triaged" if found.status == "open" else found.status))
    return saved


def settle(store: Store, change: Change, found: Iterable[r.Finding]) -> None:
    """A cause is resolved when nothing of it is left to do."""
    for ident in dict.fromkeys(f.cause for f in found if f.cause):
        cause = store.get(ident)
        members = [store.get(f) for f in cause.members]
        if cause.status in causes.ACTIVE and all(f.status in r.CLOSED for f in members):
            told = ", ".join(f"{n} {k}" for k, n in sorted(Counter(f.status for f in members).items()))
            change.save(replace(cause, status="resolved", reason=f"All findings are settled: {told}."))


# Reading ---------------------------------------------------------------------------------------------------------

def _places(store: Store, members: Iterable[r.Finding]) -> list[str]:
    return list(dict.fromkeys(title(store, r.split_ref(store.get(d).occurrence)[0]) for f in members for d in f.decisions))


def _who(store: Store, found: r.Finding) -> str:
    """Who said last that this is wrong. Of several findings the least sure one counts."""
    return judged.by(found, [store.get(d) for d in found.decisions])


def _row(store: Store, ident: str, status: str, owner: str, name: str, mechanism: str, remedy: str, members: list[r.Finding], **more: Any) -> dict[str, Any]:
    ends = [str(f.extra["until"]) for f in members if f.status == "deferred" and f.extra and "until" in f.extra]
    return {"id": ident, "status": status, "owner": owner, "title": name, "mechanism": mechanism, "remedy": remedy, "findings": [f.id for f in members],
            "statuses": dict(sorted(Counter(f.status for f in members).items())), "severity": min((f.severity for f in members), key=r.SEVERITIES.index), "places": _places(store, members), "judged": min((_who(store, f) for f in members), key=(judged.RULES, judged.EARLIER, judged.AI, judged.PERSON).index), "until": min(ends, default=""), **more}


def _recorded(store: Store, item: r.Cause) -> dict[str, Any]:
    return _row(store, item.id, item.status, item.owner, item.title, item.mechanism, item.remedy, [store.get(f) for f in item.members], reason=item.reason, lineage=[x.source for x in item.lineage],
                positions=[{"actor": p.actor, "owner": p.owner, "reason": p.reason, "at": p.at} for p in item.positions], fixes=[f"{f.id}@{f.rev} {f.status}" for f in fixes(store, item.id)])


def rows(store: Store) -> dict[str, list[dict[str, Any]]]:
    """Recorded causes and what a rule proposes for the findings that have none."""
    kept = [c for c in store.heads("cause") if c.members]
    return {"causes": [_recorded(store, c) for c in kept],
            "proposals": [_offered(store, p) for p in causes.proposals(store)]}


def _offered(store: Store, item: causes.Proposal) -> dict[str, Any]:
    return _row(store, item.id, "proposal", item.owner, item.mechanism.title, item.mechanism.text, item.mechanism.remedy, list(item.members), joins=item.joins)


def _told(row: dict[str, Any]) -> list[str]:
    lines = [f"{row['id']}  {row['status']}  {row['severity']}  {row['owner']}  {count(len(row['findings']), 'finding')} in {count(len(row['places']), 'place')}", f"  {row['title'][:160]}", f"  {row['mechanism'][:300]}", f"  Fix: {row['remedy'][:300]}"]
    if row.get("joins"):
        lines.append(f"  The same as in {row['joins']}. Use kazproof group join")
    lines += [f"  {p['actor']} says {p['owner']}: {p['reason'][:200]}" for p in row.get("positions", ())] if row["status"] == "disputed" else []
    lines += [f"    {x}" for x in row["places"][:SHOWN]]
    return lines + ([f"    and {len(row['places']) - SHOWN} more"] if len(row["places"]) > SHOWN else [])


def listing(config: Path, *, old: bool = False, state_dir: Path | None = None) -> Outcome:
    """`old` also shows causes that were merged, split, withdrawn or resolved."""
    from .searching import Reader  # It needs this module itself.
    project = load_project(config, state_dir=state_dir)
    with open_store(project) as opened:
        store = Reader(opened)
        found = rows(store)
        total = sum(1 for _ in causes.outstanding(store))
        store.share()
    active = [c for c in found["causes"] if c["status"] in causes.ACTIVE]
    past = [c for c in found["causes"] if c["status"] not in causes.ACTIVE]
    held = sum(n for c in active for k, n in c["statuses"].items() if k not in r.CLOSED)
    waiting = sum(len(p["findings"]) for p in found["proposals"])
    lines = [f"{count(total, 'open finding')}. {held} in {count(len(active), 'cause')}, {waiting} in {count(len(found['proposals']), 'proposal')}"]
    for name, items in (("Causes", active), ("Proposed. Use kazproof group confirm", found["proposals"]), ("Earlier", past if old else [])):
        lines += ["", name, *(x for row in items[:SHOWN] for x in _told(row))] if items else []
    hidden = sum(max(0, len(x) - SHOWN) for x in (active, found["proposals"], past if old else ()))
    return Outcome("group list", {**found, "open": total, "in_causes": held, "in_proposals": waiting}, lines + ([f"{hidden} more in --json"] if hidden else []), suppressed=hidden + (0 if old else len(past)))


def _member(store: Store, today: present.Today, found: r.Finding) -> dict[str, Any]:
    """A finding with what is said at each of its places."""
    placed = [store.get(r.split_ref(store.get(d).occurrence)[0]) for d in found.decisions]
    return {"id": found.id, "title": found.title, "type": found.type, "severity": found.severity, "status": found.status, "owner": found.owner, "actual": found.actual, "impact": found.impact, "reason": found.reason, "judged": _who(store, found), "until": str((found.extra or {}).get("until", "")), "rules": settling.rules(store, found),
            "places": [{"occurrence": o.id, "place": title(store, o.id), "language": o.language, "text": "" if o.method in PAIRED else store.get(o.claim).text, **today.beside(o)} for o in placed]}


def show(config: Path, ident: str, *, state_dir: Path | None = None) -> Outcome:
    """A cause or a proposal with every finding, what else belongs to it, and its history."""
    project = load_project(config, state_dir=state_dir)
    with open_store(project) as store:
        offered, record = causes.proposals(store), store.find(ident)
        if record is not None and record.kind != "cause":
            raise InvalidInput(f"name a cause, {ident} is a {record.kind}")
        chosen = next((p for p in offered if p.id == ident), None)
        if record is None and chosen is None:
            raise NotFound(f"{ident} is no cause, and it is not proposed any more. Use kazproof group list")
        members, today = [store.get(f) for f in record.members] if record is not None else chosen.members, present.newest(store)
        row = {**(_recorded(store, record) if record is not None else _offered(store, chosen)), "members": [_member(store, today, f) for f in members], "same": [p.id for p in offered if p.joins == ident],
               "history": [{"revision": x.rev, "status": x.status, "owner": x.owner, "reason": x.reason, "actor": who, "at": at} for x in (store.history(ident) if record is not None else ()) for who, at in [store.written(x.ref)]]}
    lines = _told(row)[:-len(row["places"][:SHOWN + 1]) or None]  # The places stand with their findings.
    for found in row["members"][:SHOWN]:
        lines += ["", f"{found['id']}  {found['severity']}  {found['status']}  {found['owner']}" + (f"  until {found['until']}" if found["until"] else ""), *(x for p in found["places"][:SHOWN] for x in (f"  {p['place']}  {p['text'][:200]}".rstrip(), *(f"    {y}" for y in (present.told(p["today"]) if "today" in p else ()))))]
    hidden = max(0, len(row["members"]) - SHOWN) + sum(max(0, len(f["places"]) - SHOWN) for f in row["members"][:SHOWN])
    lines += [*([f"{hidden} more in --json"] if hidden else []), *(["", f"The same cause: {', '.join(row['same'])}. Use kazproof group join"] if row["same"] else []), *(["", *(f"{x['at']}  {x['status']} by {x['actor']}  {x['reason'][:200]}".rstrip() for x in row["history"])] if row["history"] else [])]
    return Outcome("group show", {"cause": row}, lines, suppressed=hidden)


# Changing --------------------------------------------------------------------------------------------------------

def _changed(config: Path, state_dir: Path | None, clock: Clock, act: Callable[[Store], tuple[str, dict[str, Any], list[str]]]) -> Outcome:
    project = load_project(config, state_dir=state_dir)
    with open_store(project, readonly=False, clock=clock) as store:
        command, result, lines = act(store)
        result["causes"] = [_recorded(store, store.get(i)) for i in result["causes"]]
    return Outcome(command, result, lines)


def confirm(config: Path, idents: list[str], *, name: str | None = None, mechanism: str | None = None, remedy: str | None = None, owner: r.Owner | None = None, reason: str, actor: str,
            state_dir: Path | None = None, clock: Clock = system_clock) -> Outcome:
    """Record a proposed cause, or one that a person sees in findings of their choice."""
    why = given(reason, "a cause")

    def act(store: Store) -> tuple[str, dict[str, Any], list[str]]:
        found, offered = [], {p.id: p for p in causes.proposals(store)}
        chosen = [offered[i] for i in dict.fromkeys(idents) if i in offered]
        given = [i for i in dict.fromkeys(idents) if i not in offered]
        for ident in [i for i in given if i.startswith("cause:")]:
            if store.find(ident) is None:
                raise NotFound(f"{ident} is no longer proposed, the findings changed. Use kazproof group list")
        known = [agreed(active(store, i)) for i in given if i.startswith("cause:")]
        with store.change("group", actor=actor, reason=why) as change:
            words = {k: v for k, v in (("title", name), ("mechanism", mechanism), ("remedy", remedy), ("owner", owner)) if v}
            if picked := _free(_findings(store, [i for i in given if not i.startswith("cause:")])):
                if not (name and mechanism and remedy):
                    raise InvalidInput("say what the findings have in common with --title, --mechanism and --remedy")
                new = r.Cause(id=r.make_id("cause", "chosen", *sorted(f.id for f in picked)), rev=1, project=store.project, members=tuple(f.id for f in picked), status="confirmed", reason=why, scope=_shared(causes.mechanism(store, f).scope for f in picked),
                              **{"owner": causes.side(picked), **words})
                found.append(put(change, new, picked, owner))
            for item in chosen:
                new = r.Cause(id=item.id, rev=1, project=store.project, title=item.mechanism.title, mechanism=item.mechanism.text, remedy=item.mechanism.remedy, members=tuple(f.id for f in item.members), status="confirmed", reason=why,
                              scope=item.mechanism.scope, owner=item.owner)
                found.append(put(change, replace(new, **words), item.members, owner))
            for item in known:
                found.append(put(change, replace(item, status="confirmed", reason=why, **words), [f for f in _findings(store, item.members) if f.status not in r.CLOSED], owner))
        return "group confirm", {"causes": [c.id for c in found]}, [f"{c.id}  {count(len(c.members), 'finding')} for {c.owner}  {c.title[:160]}" for c in found]
    return _changed(config, state_dir, clock, act)


def join(config: Path, ident: str, findings: list[str], *, reason: str, actor: str, state_dir: Path | None = None, clock: Clock = system_clock) -> Outcome:
    """Add findings to a cause, for example another copy of the same mistake. A proposal stands for all of its findings."""
    why = given(reason, "a change of a cause")

    def act(store: Store) -> tuple[str, dict[str, Any], list[str]]:
        cause, offered = active(store, ident), {p.id: [f.id for f in p.members] for p in causes.proposals(store)}
        members = _free(_findings(store, [f for i in findings for f in offered.get(i, [i])]))
        with store.change("group", actor=actor, reason=why) as change:
            cause = put(change, replace(cause, members=(*cause.members, *(f.id for f in members)), reason=why), members)
        return "group join", {"causes": [cause.id]}, [f"{cause.id} has {count(len(cause.members), 'finding')} now"]
    return _changed(config, state_dir, clock, act)


def merge(config: Path, idents: list[str], *, name: str | None = None, mechanism: str | None = None, remedy: str | None = None, owner: r.Owner | None = None, reason: str, actor: str, state_dir: Path | None = None,
          clock: Clock = system_clock) -> Outcome:
    """One new cause for the findings of several. The earlier ones keep their members and say what became of them."""
    why = given(reason, "a merge")

    def act(store: Store) -> tuple[str, dict[str, Any], list[str]]:
        olds = [agreed(active(store, i)) for i in dict.fromkeys(idents)]
        if len(olds) < 2:
            raise InvalidInput("name at least two causes")
        for item in olds:
            _idle(store, item)
        members = _findings(store, (f for c in olds for f in c.members))
        owners = {c.owner for c in olds}
        new = r.Cause(id=r.make_id("cause", "merged", *sorted(c.ref for c in olds)), rev=1, project=store.project, title=name or olds[0].title, mechanism=mechanism or olds[0].mechanism, remedy=remedy or olds[0].remedy, members=tuple(f.id for f in members),
                      owner=owner or (owners.pop() if len(owners) == 1 else "unassigned"), scope=_shared(c.scope for c in olds), status="confirmed", reason=why, lineage=tuple(r.Lineage("merged", c.ref) for c in olds))
        with store.change("group", actor=actor, reason=why) as change:
            for item in olds:
                change.save(replace(item, status="merged", reason=f"Merged into {new.id}. {why}"))
            put(change, new, members, owner)
        return "group merge", {"causes": [new.id, *(c.id for c in olds)]}, [f"{new.id}  {count(len(members), 'finding')} from {count(len(olds), 'cause')}"]
    return _changed(config, state_dir, clock, act)


def split(config: Path, ident: str, findings: list[str], *, name: str | None = None, mechanism: str | None = None, remedy: str | None = None, owner: r.Owner | None = None, reason: str, actor: str, state_dir: Path | None = None,
          clock: Clock = system_clock) -> Outcome:
    """Two new causes, one for the named findings and one for the others. The earlier one keeps its members."""
    why = given(reason, "a split")

    def act(store: Store) -> tuple[str, dict[str, Any], list[str]]:
        old = agreed(active(store, ident))
        _idle(store, old)
        chosen = {f.id for f in _findings(store, findings)}
        if foreign := chosen - set(old.members):
            raise InvalidInput(f"{sorted(foreign)[0]} does not belong to {old.id}")
        if not chosen or chosen == set(old.members):
            raise InvalidInput("name some of the findings, and leave at least one")
        parts = []
        with store.change("group", actor=actor, reason=why) as change:
            change.save(replace(old, status="split", reason=f"Split. {why}"))
            for own, words in ((True, {k: v for k, v in (("title", name), ("mechanism", mechanism), ("remedy", remedy), ("owner", owner)) if v}), (False, {})):
                members = _findings(store, (f for f in old.members if (f in chosen) is own))
                new = replace(old, id=r.make_id("cause", "split", old.ref, *sorted(f.id for f in members)), rev=1, members=tuple(f.id for f in members), status="confirmed", reason=why, lineage=(r.Lineage("split", old.ref),), positions=(), origin=None)
                parts.append(put(change, replace(new, **words), members, words.get("owner")))
        return "group split", {"causes": [c.id for c in parts] + [old.id]}, [f"{c.id}  {count(len(c.members), 'finding')}  {c.title[:160]}" for c in parts]
    return _changed(config, state_dir, clock, act)


def withdraw(config: Path, ident: str, *, reason: str, actor: str, state_dir: Path | None = None, clock: Clock = system_clock) -> Outcome:
    """The findings have no common cause after all. They stay open, each on its own."""
    why = given(reason, "a withdrawal")

    def act(store: Store) -> tuple[str, dict[str, Any], list[str]]:
        cause = _neutral(active(store, ident), actor)
        _idle(store, cause)
        members = _findings(store, cause.members)
        with store.change("group", actor=actor, reason=why) as change:
            change.save(replace(cause, status="withdrawn", reason=why))
            for found in members:
                change.save(replace(found, cause=None))
        left = sum(f.status not in r.CLOSED for f in members)
        return "group withdraw", {"causes": [cause.id], "released": [f.id for f in members]}, [f"{cause.id} is withdrawn, {count(left, 'finding')} still open"]
    return _changed(config, state_dir, clock, act)


def dispute(config: Path, ident: str, *, owner: r.Owner, reason: str, actor: str, state_dir: Path | None = None, clock: Clock = system_clock) -> Outcome:
    """Somebody else should act. Every position is kept until a person decides with `assign`."""
    why = given(reason, "a dispute")

    def act(store: Store) -> tuple[str, dict[str, Any], list[str]]:
        cause = active(store, ident)
        if owner == cause.owner and cause.status != "disputed":
            raise InvalidInput(f"{cause.id} already names {owner}")
        said = r.Position(actor=actor, owner=owner, reason=why, at=utc_text(store.clock()))
        with store.change("group", actor=actor, reason=why) as change:
            change.save(replace(cause, status="disputed", reason=why, positions=(*cause.positions, said)))
        return "group dispute", {"causes": [cause.id]}, [f"{cause.id} is disputed. {cause.owner} stays responsible until somebody decides with kazproof group assign"]
    return _changed(config, state_dir, clock, act)


def assign(config: Path, ident: str, *, owner: r.Owner, reason: str, actor: str, state_dir: Path | None = None, clock: Clock = system_clock) -> Outcome:
    """Decide who has to act for all findings of a cause. New evidence does not change that any more."""
    why = given(reason, "a decision about the owner")

    def act(store: Store) -> tuple[str, dict[str, Any], list[str]]:
        cause = _neutral(active(store, ident), actor)
        with store.change("group", actor=actor, reason=why) as change:
            put(change, replace(cause, status="confirmed", owner=owner, reason=why), _findings(store, cause.members), owner)
        return "group assign", {"causes": [cause.id]}, [f"{owner} has to act on {cause.id}"]
    return _changed(config, state_dir, clock, act)
