"""Propose a correction for a cause, try it and let somebody else approve it. No source is ever written, a patch is a file for a person."""
from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Callable, Collection, Iterable, Mapping
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

from ..compare.values import as_number
from ..domain import records as r
from ..domain.errors import Conflict, InvalidInput, NotFound
from ..domain.people import person
from ..domain.wire import canonical, digest_bytes, loads
from ..evidence.view import View
from ..project import Project, load_project
from ..review import causes, patch
from ..review.edits import LOCAL, Place, passage, plan, with_words, written
from ..review.recorded import Restated, revise
from ..review.rewrite import Unwritable
from ..storage.folder import replace_all
from ..storage.store import Change, Clock, Store, system_clock
from .capture import current_view, latest_snapshot
from .following import followed, last_evaluation
from .grouping import active, agreed, editors, fixes, given, newest
from .outcome import Outcome, count, shown_at
from .rehearsing import Rehearsal, rehearse, successor
from .workspace import open_store, outside

FORMAT, FILES = "kazproof-fix", "kazproof-patches"
OPEN = ("proposed", "failed", "reopened")  # a new proposal continues these
SHOWN = 20
WAYS = {"publish": "publish the page again", "product": "change the product", "policy": "decide what the policy says", "unwritten": "write it", "wrong": "still wrong with the patch", "review": "read it again after the change",
        "settled": "right with the patch", "changed": "changed", "open": "still open"}
LIMIT = 16 * 1024 * 1024


@dataclass
class Draft:
    """A correction before anybody records it."""

    places: list[Place]
    files: dict[tuple[str, str], tuple[bytes | None, bytes | None]]  # content before and after
    by_hand: set[tuple[str, str]]
    patches: dict[str, str]
    trial: Rehearsal | None = None
    claims: list[dict[str, Any]] = field(default_factory=list)  # recorded statements that have to be changed in their file
    words: Mapping[str, str] = field(default_factory=dict)  # what a person wrote for single places


# Building --------------------------------------------------------------------------------------------------------

def _current(store: Store, project: Project) -> dict[str, Any]:
    """The last evaluation, if it knows the newest captures. A proposal for old findings would be a guess."""
    last = last_evaluation(store)
    now = {s.id: v.id if (v := latest_snapshot(store, r.named_id("source", s.id))) else None for s in project.sources}
    if last["snapshots"] != now:
        raise Conflict("the sources were captured again after the last evaluation, run kazproof watch first")
    return last


def _text(data: bytes, name: str) -> str:
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        raise InvalidInput(f"{name} is not UTF-8, so a patch cannot describe it") from None


def _read(path: Path, what: str) -> bytes:
    with path.open("rb") as stream:
        data = stream.read(LIMIT + 1)
    if len(data) > LIMIT:
        raise InvalidInput(f"{what} exceeds 16 MiB")
    return data


def _by_hand(store: Store, project: Project, patches: Mapping[str, Path], views: Mapping[str, View | None]) -> dict[tuple[str, str], tuple[bytes | None, bytes | None]]:
    """What the patches of a person do to the captured files."""
    local = {s.id: s for s in project.sources if s.kind in LOCAL}
    result: dict[tuple[str, str], tuple[bytes | None, bytes | None]] = {}
    for name, file in patches.items():
        if name not in local:
            raise InvalidInput(f"a patch can change {', '.join(local) or 'no source of this project'}, not {name}")
        source = r.named_id("source", name)
        view = views[source]
        if view is None:
            raise Conflict(f"{name} has no snapshot yet")
        for item in patch.parse(_text(_read(file, "the patch"), file.name)):
            if item.path in view.entries and view.entries[item.path].blob is None:
                raise Conflict(f"{name}/{item.path} was not read, so nobody knows what the patch changes")
            old = view.data(item.path) if item.path in view.entries else None
            new = patch.apply(item, None if old is None else _text(old, f"{name}/{item.path}"))
            result[source, item.path] = old, None if new is None else new.encode("utf-8")
    return result


def _claims(store: Store, places: list[Place], file: Path | None) -> tuple[list[dict[str, Any]], dict[str, str]]:
    """Statements that somebody recorded in a file. The file has to follow the pages, or it asks for the old words again."""
    changed: dict[str, list[Place]] = defaultdict(list)
    follow = {p.occurrence.id for p in places if p.edit.way == "publish"}
    for place in places:
        claim = store.get(place.occurrence.claim)
        if place.edit.after and claim.origin is not None and claim.origin.namespace.startswith("authored:"):
            changed[claim.id].append(place)
    raw = before = _text(_read(file, "the file of claims"), file.name) if file else ""
    rows, patched = [], False
    for ident, found in changed.items():
        claim = store.get(ident)
        others = {o.id for o in store.referrers(ident, kind="occurrence", role="claim") if o.state != "removed"} - follow - {p.occurrence.id for p in found}
        after = {successor(store, claim, p.edit).text for p in found}
        row = {"claim": ident, "file": claim.origin.namespace.partition(":")[2], "before": claim.text, "after": next(iter(after)) if len(after) == 1 else "", "note": ""}
        values = {p.edit.value for p in found}
        old = as_number(claim.predicate.value) if claim.predicate is not None else None
        try:
            if others:
                raise Unwritable(f"{count(len(others), 'other place states', 'other places state')} the former text, so the claim has to be divided")
            if len(after) != 1 or len(values) != 1 or None in values and old is not None:
                raise Unwritable("the places do not say the same afterwards")
            if file and file.stem == row["file"]:
                raw = revise(raw, claim.origin.id, Restated({claim.text: row["after"], **{p.edit.before: p.edit.after for p in found}}, old, as_number(values.pop())))
                patched = True
            else:
                row["note"] = "Change it in the file and record the file again."
        except Unwritable as error:
            row["note"] = f"{str(error)[0].upper()}{str(error)[1:]}."
        rows.append(row)
    return rows, {"claims": patch.make(file.name, before, raw)} if patched else {}


def draft(store: Store, project: Project, cause: r.Cause, *, by_hand: Mapping[str, Path], words: Mapping[str, str], claims: Path | None, actor: str) -> Draft:
    moment = _current(store, project)["moment"]
    members = [f for f in map(store.get, cause.members) if f.status not in (*r.CLOSED, "awaiting_verification")]
    if not members:
        raise Conflict(f"{cause.id} has no open finding")
    items = {i: store.get(i) for f in members for d in f.decisions for i in [r.split_ref(store.get(d).occurrence)[0]]}
    placed = {o.id: o for o in followed(store, items.values())}
    views = {i: current_view(store, i) for i in {*(o.source for o in items.values()), *(r.named_id("source", s.id) for s in project.sources)}}
    places = plan(store, members, views, placed, {s.rendered for s in project.sites} - {s.source for s in project.sites})
    files = _by_hand(store, project, by_hand, views)
    hands = set(files)
    places = [replace(p, swap=None, edit=replace(p.edit, after="", value=None, note=p.edit.note or "The patch does not change it.")) if p.swap and p.file in hands else p for p in places]
    places = with_words(places, words, views)
    if both := [p for p in places if p.occurrence.id in words and p.file in hands]:
        raise InvalidInput(f"a patch changes {both[0].file[1]} already, write the words for {both[0].occurrence.id} there")
    hands |= {p.file for p in places if p.occurrence.id in words}
    files |= {(source, path): (views[source].data(path), data) for (source, path), data in written(places, views)}
    trial = rehearse(store, project, moment, places, {k: new for k, (_, new) in files.items()}, by_hand=hands, actor=actor)
    changes: dict[str, dict[str, tuple[str | None, str | None]]] = defaultdict(dict)
    for (source, path), pair in files.items():
        changes[source.partition(":")[2]][path] = tuple(None if x is None else _text(x, path) for x in pair)
    rows, extra = _claims(store, trial.places, claims)
    return Draft(trial.places, files, hands, {**{n: patch.make_all(x) for n, x in sorted(changes.items())}, **extra}, trial, rows, words)


# Telling ---------------------------------------------------------------------------------------------------------

def _bundle(found: Draft) -> dict[str, Any]:
    """What a reader and a verifier need later, kept with the proposal."""
    sha = lambda data: None if data is None else digest_bytes(data)  # noqa: E731
    return {"format": FORMAT, "schema": 1, "patches": found.patches, "states": found.trial.states, "opened": found.trial.opened, "claims": found.claims, "words": dict(found.words),
            "files": [{"source": s.partition(":")[2], "path": p, "before": sha(a), "after": sha(b), "by_hand": (s, p) in found.by_hand} for (s, p), (a, b) in sorted(found.files.items())]}


def bundle_of(store: Store, item: r.Remediation) -> dict[str, Any]:
    if item.patch is None:
        return {"patches": {}, "states": {}, "opened": [], "claims": [], "files": [], "words": {}}
    data = loads(store.blobs.get(item.patch).decode("utf-8"), "correction")
    if data.get("format") != FORMAT or data.get("schema") != 1:
        raise InvalidInput(f"{item.id} has a patch that another program wrote")
    return _visible(store, data)


def _visible(store: Store, data: dict[str, Any]) -> dict[str, Any]:
    """Without the lines and patches that show a document that may not be seen now. The records of the workspace cannot hide them, because this is a file of its own."""
    if store.withheld is None:
        return data
    hides = store.withheld.hides
    closed = {x["source"] for x in data["files"] if hides(f"source:{x['source']}", x["path"])}
    return {**data, "opened": [x for x in data["opened"] if "rests" in x and not any(hides(*place.split(" ", 1)) for place in x["rests"])],  # An older file does not name the documents.
            "files": [x for x in data["files"] if not hides(f"source:{x['source']}", x["path"])], "patches": {k: v for k, v in data["patches"].items() if k not in closed}}

def described(store: Store, item: r.Remediation, bundle: Mapping[str, Any]) -> dict[str, Any]:
    cause = store.get(item.cause)
    planned = item.status in ("proposed", "approved", "rejected")
    places = []
    for ref, edit in zip(item.affected, item.places, strict=True):
        old = store.get(ref)
        places.append({"occurrence": ref, "place": f"{old.source.partition(':')[2]}/{old.locator.label() if old.locator.path else old.path}", "decision": edit.decision, "way": edit.way, "before": edit.before, "after": edit.after, "value": edit.value,
                       "note": edit.note, "words": bundle.get("words", {}).get(edit.occurrence, ""), "state": bundle["states"].get(edit.occurrence, "") if planned else "open" if edit.occurrence in item.outstanding else "changed"})
    return {"id": item.id, "revision": item.rev, "status": item.status, "cause": cause.id, "title": cause.title, "editor": item.editor, "editors": sorted(editors(store, item) | ({person(item.editor)} if item.status == "proposed" else set())), "summary": item.summary, "approved_by": item.approved_by, "verifier": item.verifier, "reason": item.reason,
            "before": list(item.before), "after": list(item.after), "outstanding": list(item.outstanding), "checks": list(item.checks), "places": places, "states": dict(sorted(Counter(p["state"] for p in places).items())),
            **{k: bundle[k] for k in ("files", "patches", "claims")}, "opened": [{k: v for k, v in x.items() if k != "rests"} for x in bundle["opened"]]}


def _told(row: Mapping[str, Any]) -> list[str]:
    approved = f", approved by {row['approved_by']}" if row["approved_by"] else ""
    lines = [f"{row['id']}  {row['status']}  by {row['editor']}{approved}  for {row['cause']}", f"  {row['title'][:160]}", f"  {row['summary'][:300]}", *([f"  {row['reason'][:300]}"] if row["reason"] else []),
             "", f"{count(len(row['places']), 'place')}: " + ", ".join(f"{n} to {WAYS[s]}" if s in ("publish", "product", "policy", "unwritten", "review") else f"{n} {WAYS.get(s, s)}" for s, n in row["states"].items())]
    for place in row["places"][:SHOWN]:
        lines.append(f"  {place['place']}  {WAYS.get(place['state'], place['state'])}")
        lines += [f"    - {place['before'][:300]}", f"    + {place['after'][:300]}"] if place["after"] else [f"    {place['before'][:300]}"] if place["before"] else []
        lines += [f"    {place['note'][:300]}"] if place["note"] else []
    if len(row["places"]) > SHOWN:
        lines.append(f"  and {len(row['places']) - SHOWN} more")
    if row["status"] not in ("proposed", "approved", "rejected"):  # What the trial said is history now.
        return lines
    if new := _new(row):
        lines += ["", "The correction would lead to", *(f"  {', '.join(x['places'][:3])}  {x['title'][:160]}" + (f"  {x['reason'][:200]}" if x["reason"] != x["title"] else "") for x in new[:SHOWN])]
    if late := [p for x in row["opened"] if x["kind"] == "unpublished" for p in x["places"]]:
        lines += ["", f"{count(len(late), 'page')} would wait for the site to be published again"]
    if row["claims"]:
        lines += ["", "Recorded statements that have to follow", *(f"  {x['claim']} in {x['file']}  {x['after'][:160]}  {x['note']}".rstrip() for x in row["claims"][:SHOWN])]
    if row["patches"]:
        lines += ["", f"Patches: {', '.join(row['patches'])} for {count(len(row['files']), 'file')}. No source was changed"]
    return lines


def _new(row: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    """What would be wrong elsewhere. A site is always behind until somebody publishes it."""
    return [x for x in row["opened"] if x["kind"] != "unpublished"]


def _hidden(row: Mapping[str, Any]) -> int:
    return sum(max(0, len(x) - SHOWN) for x in (row["places"], _new(row), row["claims"]))


def save_patches(project: Project, folder: Path, patches: Mapping[str, str], about: Mapping[str, Any]) -> list[str]:
    """One file for each source. Returns their names."""
    names = {f"{name.lower()[:80]}.patch": text for name, text in patches.items()}
    if len(names) != len(patches):
        names = {f"{n}-{name.lower()[:70]}.patch": text for n, (name, text) in enumerate(patches.items(), 1)}
    return list(replace_all(outside(project, folder), FILES, {n: t.encode("utf-8") for n, t in names.items()}, {"project": project.project, **about})["files"])


def _outcome(command: str, project: Project, row: dict[str, Any], output: Path | None, *, recorded: bool) -> Outcome:
    lines, files = _told(row), []
    if output is not None and not row["patches"]:
        lines += ["Nothing was written, because every place needs a person"]
    elif output is not None:
        try:
            files = save_patches(project, output, row["patches"], {"fix": row["id"], "revision": row["revision"], "status": row["status"]})
        except Conflict as error:
            raise Conflict(f"{error}. {row['id']} is recorded, use kazproof fix show with another folder" if recorded else str(error)) from None
        lines += [f"Wrote {', '.join(files)} to {shown_at(output)}. Apply a patch in the folder of its source, for example with git apply"]
    if not recorded:
        lines += ["Nothing was recorded"]
    bad = bool(_new(row)) or "wrong" in row["states"]
    return Outcome(command, {"fix": row, "recorded": recorded}, lines, "findings" if bad and command == "fix propose" else "ok", suppressed=_hidden(row), artifacts=files)


# Deciding --------------------------------------------------------------------------------------------------------

def _named(store: Store, ident: str) -> r.Remediation:
    """A correction, or the one of a cause."""
    record = store.get(ident)
    if record.kind == "cause":
        found = fixes(store, record.id)
        if len(found) != 1:
            raise NotFound(f"nobody proposed a correction for {ident}" if not found else f"{ident} has several corrections, name one of {', '.join(f.id for f in found)}")
        return found[0]
    if record.kind != "remediation":
        raise InvalidInput(f"name a correction or its cause, {ident} is a {record.kind}")
    return record


def moved(store: Store, change: Change, item: r.Remediation, status: r.FindingStatus, *, among: Iterable[r.FindingStatus], only: Collection[str] | None = None) -> None:
    """Findings follow their correction. Exceptions and settled ones stay as they are."""
    allowed = set(among)
    for found in map(store.get, store.get(item.cause).members):
        if found.status in allowed and (only is None or found.id in only):
            change.save(replace(found, status=status))


def propose(config: Path, ident: str, *, summary: str = "", patches: Mapping[str, Path] | None = None, words: Mapping[str, str] | None = None, claims: Path | None = None, output: Path | None = None, dry_run: bool = False, actor: str,
            state_dir: Path | None = None, clock: Clock = system_clock) -> Outcome:
    """Write the correction that the evidence asks for, or take one that a person wrote, and try it before anybody uses it. `words` has the new words of a person for single places."""
    project = load_project(config, state_dir=state_dir)
    if output is not None:
        outside(project, output)
    with open_store(project, readonly=False, clock=clock) as store:
        cause = agreed(active(store, ident))
        if cause.status != "confirmed":
            raise Conflict(f"{ident} is {cause.status}, confirm it first")
        known = store.find(r.make_id("remediation", cause.id))
        if busy := [f for f in fixes(store, cause.id) if f.status in ("approved", "applied", "awaiting_verification") or f.status in OPEN and (known is None or f.id != known.id)]:
            raise Conflict(f"{busy[0].id} is {busy[0].status} for {cause.id}, reject or verify it first")
        found = draft(store, project, cause, by_hand=patches or {}, words=words or {}, claims=claims, actor=actor)
        blob = canonical(_bundle(found)).encode("utf-8")
        snapshots = {p.occurrence.source for p in found.places} | {s for s, _ in found.files} | {store.get(store.get(e).selector).source for p in found.places for e in store.get(p.edit.decision).evidence}
        item = r.Remediation(id=r.make_id("remediation", cause.id), rev=known.rev + 1 if known else 1, project=store.project, cause=cause.id, status="proposed", editor=actor, summary=summary.strip() or cause.remedy, patch=digest_bytes(blob),
                             before=tuple(sorted(v.id for s in snapshots if (v := latest_snapshot(store, s)) is not None)), affected=tuple(store.get(p.occurrence.id).ref for p in found.places), places=tuple(p.edit for p in found.places))
        if not dry_run:
            store.blobs.put(blob)
            with store.change("fix", actor=actor, reason=item.summary[:300]) as change:
                item = change.save(item)
                moved(store, change, item, "proposed", among=("open", "triaged"))
        row = described(store, item, loads(blob.decode("utf-8"), "correction"))
    return _outcome("fix propose", project, row, output, recorded=not dry_run)


def _passages(store: Store, item: r.Remediation) -> dict[str, str]:
    """What stands in the files now at each place that a person could write. Whoever writes other words begins with this."""
    if item.status not in (*OPEN, "rejected"):
        return {}
    wanted = [store.get(e.occurrence) for e in item.places if e.way == "text"]
    views = {s: current_view(store, s) for s in {o.source for o in wanted}}
    return {o.id: passage(views[o.source], o) for o in followed(store, wanted)}


def _judged(store: Store, item: r.Remediation) -> list[dict[str, Any]]:
    """Every verification with its receipts: what was looked at, how it ended there, and what the same check says about the former state."""
    rows = []
    for old in store.history(item.id):
        if old.status not in ("verified", "failed") or not old.checks:
            continue
        receipts = [store.get(x) for x in old.checks]
        row = {"revision": old.rev, "outcome": old.status, "verifier": old.verifier, "at": receipts[0].performed_at, "reason": old.reason, "receipts": [], "places": [], "withheld": store.withheld is not None}
        if store.withheld is None:  # The file names documents that nobody can see in the records any more.
            proof = loads(store.blobs.get(receipts[0].artifact).decode("utf-8"), "verification")
            row |= {"places": proof["places"], "receipts": [{"id": x.id, "name": x.name, "outcome": x.outcome, "revision": x.revision, "environment": x.environment, "population": x.population, "limitations": list(x.limitations)} for x in receipts],
                    "left": {k: len(proof[k]) for k in ("unpublished", "others", "brought", "disagreeing", "eased")}}
        rows.append(row)
    return rows


def show(config: Path, ident: str, *, output: Path | None = None, state_dir: Path | None = None) -> Outcome:
    project = load_project(config, state_dir=state_dir)
    with open_store(project) as store:
        item = _named(store, ident)
        row, passages = described(store, item, bundle_of(store, item)), _passages(store, item)
        for place in row["places"]:
            place["passage"] = passages.get(r.split_ref(place["occurrence"])[0], "")
        row["verifications"] = _judged(store, item)
        row["history"] = [{"revision": x.rev, "status": x.status, "editor": x.editor, "reason": x.reason, "actor": who, "at": at} for x in store.history(item.id) for who, at in [store.written(x.ref)]]
    found = _outcome("fix show", project, row, output, recorded=True)
    found.lines += ["", *(f"{x['at']}  {x['status']} by {x['actor']}  {x['reason'][:200]}".rstrip() for x in row["history"])]
    return found


def listing(config: Path, *, old: bool = False, state_dir: Path | None = None) -> Outcome:
    """`old` also shows corrections that were rejected or verified."""
    project = load_project(config, state_dir=state_dir)
    with open_store(project) as store:
        rows = [{k: v for k, v in described(store, f, bundle_of(store, f)).items() if k not in ("patches", "files", "claims", "places")} | {"places": len(f.places)} for f in store.heads("remediation")]
        bare = [c for c in store.heads("cause") if c.status in causes.ACTIVE and not any(f.status not in ("rejected",) for f in fixes(store, c.id))]
        waiting = [{"cause": c.id, "title": c.title, "status": c.status, "owner": c.owner, "findings": len(c.members)} for c in bare]
    done = ("rejected", "verified")
    shown = [x for x in rows if old or x["status"] not in done]
    lines = [f"{count(len(shown), 'correction')}, {count(len(waiting), 'cause')} without one"]
    for row in shown[:SHOWN]:
        lines += ["", f"{row['id']}  {row['status']}  by {row['editor']}  {count(row['places'], 'place')}", f"  {row['title'][:160]}", f"  {row['summary'][:300]}"]
    if waiting:
        lines += ["", "Without a correction", *(f"  {x['cause']}  {x['status']}  for {x['owner']}  {x['title'][:160]}" for x in waiting[:SHOWN])]
    hidden = max(0, len(shown) - SHOWN) + max(0, len(waiting) - SHOWN)
    return Outcome("fix list", {"fixes": rows, "without": waiting}, lines, suppressed=hidden + len(rows) - len(shown))


def _decided(config: Path, ident: str, command: str, state_dir: Path | None, clock: Clock, act: Callable[[Store, r.Remediation, Change], r.Remediation], *, actor: str, reason: str, revision: int | None) -> Outcome:
    """`revision` is the one that this person has read. Another one can have other words."""
    project = load_project(config, state_dir=state_dir)
    with open_store(project, readonly=False, clock=clock) as store:
        item = newest(store, _named(store, ident).ref)
        if revision is not None and item.rev != revision:
            raise Conflict(f"{item.id} has changed since revision {revision}, look at revision {item.rev} first")
        with store.change("fix", actor=actor, reason=reason) as change:
            item = act(store, item, change)
        row = described(store, item, bundle_of(store, item))
    return Outcome(command, {"fix": row}, [f"{row['id']} is {row['status']}. {row['reason']}".strip()])


def approve(config: Path, ident: str, *, reason: str, actor: str, revision: int | None = None, state_dir: Path | None = None, clock: Clock = system_clock) -> Outcome:
    """Somebody else than the editor agrees with the words. Nothing is changed or verified by that."""
    why = given(reason, "an approval")

    def act(store: Store, item: r.Remediation, change: Change) -> r.Remediation:
        if item.status != "proposed":
            raise Conflict(f"{item.id} is {item.status}, only a proposal can be approved")
        if person(actor) in editors(store, item):
            raise Conflict(f"{actor} wrote a part of this correction, somebody else has to approve it")
        agreed(store.get(item.cause))
        for file in bundle_of(store, item)["files"]:
            view = current_view(store, r.named_id("source", file["source"]))
            entry = view.entry(file["path"]) if view else None
            if (entry.blob if entry else None) != file["before"]:
                raise Conflict(f"{file['source']}/{file['path']} changed after the proposal, propose the correction again")
        return change.save(replace(item, status="approved", approved_by=actor, reason=why))
    return _decided(config, ident, "fix approve", state_dir, clock, act, actor=actor, reason=why, revision=revision)


def reject(config: Path, ident: str, *, reason: str, actor: str, revision: int | None = None, state_dir: Path | None = None, clock: Clock = system_clock) -> Outcome:
    """Give a correction up. Its findings wait for another one."""
    why = given(reason, "a rejection")

    def act(store: Store, item: r.Remediation, change: Change) -> r.Remediation:
        if item.status in ("rejected", "verified"):
            raise Conflict(f"{item.id} is {item.status}")
        moved(store, change, item, "triaged", among=("proposed", "applied"))
        return change.save(replace(item, status="rejected", reason=why))
    return _decided(config, ident, "fix reject", state_dir, clock, act, actor=actor, reason=why, revision=revision)
