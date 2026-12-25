"""Judge every place of a cause again, on its new state and on the one that was wrong.

A check that does not find the former mistake proves nothing about the new state, so both answers count.
"""
from __future__ import annotations

from collections import defaultdict
from collections.abc import Callable, Collection, Iterable, Mapping
from dataclasses import dataclass, replace
from typing import Any

from ..compare.published import Point, tidy
from ..domain import records as r
from ..domain.errors import IntegrityError, InvalidInput, NotFound
from ..domain.people import person
from ..domain.wire import digest, plain
from ..evidence.assess import PLACE, Assessment, Assessor, answer, decision_id
from ..evidence import judged
from ..evidence.links import DERIVED, PAIRED, SITE_PAGE, WITHDRAWN
from ..evidence.points import granted, key, points_of, said_of, standing
from ..evidence.view import View
from ..extract.text import squash
from ..project import Project
from ..review import causes
from ..storage.store import Change, Store
from . import comparing, present
from .auditing import assessor
from .capture import current_view, latest_snapshot, view_of
from .findings import WAITS, WRONG, unseen
from .following import Captures, fewer, left_out, moved_to, times
from .tracing import title

DONE = ("right", "gone")
ABSENT = digest(None)  # stands for the content of a file that is not there
WAITING = ("waits", "record", "unread")  # somebody has to change something, or to publish it
TOLD = {"right": "is right now", "gone": "no longer says it", "wrong": "was changed and is still wrong", "waits": "still has the former state", "record": "has to follow in the file of claims", "unread": "is no longer read",
        "own": "rests on somebody who made the correction", "same": "was not changed", "review": "is not proven", "inspect": "has to be read by the verifier", "untested": "has no proof that the check finds the mistake"}


@dataclass
class Spot:
    """One place of a cause: the last answer that called it wrong, and what is true there now."""

    finding: r.Finding
    was: r.Finding  # as it was when it rested on that answer
    old: r.Decision
    keys: tuple[str, ...] = ()  # the differences that the finding is about, if a whole page was compared
    state: str = ""
    note: str = ""
    verdict: str = ""
    control: str = ""  # what the same check says about the former state
    witness: str = ""  # who called the former state wrong, if no rule can repeat that
    elsewhere: bool = False  # the evidence has another place now, so the former state was judged at the former one
    sources: Collection[str] = ()  # where the statement and its evidence stand now

    @property
    def occurrence(self) -> str:
        return r.split_ref(self.old.occurrence)[0]


# Finding the former state ----------------------------------------------------------------------------------------

def spots(store: Store, cause: r.Cause, started: Collection[str] = ()) -> list[Spot]:
    """Every place at which an open finding of the cause was wrong since it was opened last.

    `started` names the answers that a correction began with. What was wrong in between was never its aim.
    An earlier audit can also object to a statement that it did not call wrong, for example because nobody can prove it.
    """
    found = []
    for finding in map(store.get, cause.members):
        if finding.status in r.CLOSED:
            continue
        for ident, (was, keys) in _named(store, finding).items():
            wrong = [d for d in reversed(_answers(store, ident)) if (d.verdict in WRONG or d.basis == "imported") and set(keys) <= (_certain(store, d) if keys else set())]
            old = next((d for d in wrong if d.ref in started), wrong[0] if wrong else None)
            if old is None:
                raise InvalidInput(f"nobody knows any more what was wrong at {title(store, r.split_ref(store.get(ident).occurrence)[0])}")
            found.append(Spot(finding, was, old, keys))
    return sorted(found, key=lambda s: (title(store, s.occurrence), s.finding.id, s.old.id))


def _opened(revisions: list[r.Finding]) -> int:
    """Where the newest period begins in which a finding was open."""
    return max((n for n, f in enumerate(revisions) if f.status in WAITS and (not n or revisions[n - 1].status not in WAITS)), default=0)


def _named(store: Store, finding: r.Finding) -> dict[str, tuple[r.Finding, tuple[str, ...]]]:
    """The answers that a finding rested on since it was opened last, each with the differences it was about."""
    revisions, result = store.history(finding.id), {}
    for item in revisions[_opened(revisions):]:
        if item.status not in WAITS:
            break
        members = (item.extra or {}).get("members") or {}
        for ident in item.decisions:
            result[answer(store, ident).id] = item, tuple(members.get(ident, ()))
    return result


def _answers(store: Store, ident: str) -> list[r.Decision]:
    """All answers to one question about one place, the one of an earlier audit first."""
    chain = store.history(ident)
    older = chain[0].supersedes
    return [*([store.get(older)] if older and r.split_ref(older)[0] != ident else []), *chain]


def _certain(store: Store, decision: r.Decision) -> set[str]:
    return _sure(_points(map(store.get, decision.evidence)))


def _points(evidence: Iterable[r.Record]) -> dict[str, Point]:
    """The differences of two pages by their keys."""
    observed = next((e.observed for e in evidence if e.kind == "evidence" and isinstance(e.observed, Mapping) and "points" in e.observed), None)
    return {key(p)[:16]: p for p in points_of(observed)} if observed is not None else {}


def _sure(points: Mapping[str, Point]) -> set[str]:
    return {k for k, p in points.items() if not p.open}


def _alike(one: Point, two: Point) -> bool:
    """Whether two differences concern the same passage, or are the same defect of many pages."""
    if one.cause or two.cause:
        return one.cause == two.cause
    return one.view == two.view and bool(one.text) and tidy(one.text) == tidy(two.text)


def former(store: Store, spot: Spot) -> dict[str, str]:
    """The capture of each source that the old answer rested on. Of a source that its records do not name, this is the newest one before it."""
    ends, named = store.order(spot.old.ref), defaultdict(set)
    for item in (store.get(spot.old.occurrence), *map(store.get, spot.old.evidence)):
        if item.snapshot:
            named[store.get(item.snapshot).source].add(item.snapshot)
    result = {}
    for source in store.ids("source"):
        captures = store.captures(source)
        if at := [i for i, _ in captures if i in named[source]] or [i for i, event in captures if event < ends]:
            result[source] = at[-1]
    return result


# Judging ---------------------------------------------------------------------------------------------------------

def judge(store: Store, project: Project, moment: str, found: Iterable[Spot], *, editors: Collection[str]) -> None:
    """Tell for each place whether it is right now, and why not."""
    found, worker, seen = list(found), assessor(store, project, moment), Captures(store)
    for spot in found:
        item = _answered(worker, spot)
        spot.state, spot.note, spot.verdict = _judged(store, seen, spot, item, editors)
        spot.sources = {store.get(spot.occurrence).source, *(store.get(e.selector).source for e in (item.records if item else ()) if e.kind == "evidence")}
    whole = {s.finding.id for s in found} - {s.finding.id for s in found if s.state not in DONE}
    for spot in found:
        if spot.finding.id not in whole or spot.finding.status == "awaiting_verification":
            continue
        if store.get(spot.occurrence).state != "removed":
            spot.state, spot.note = "review", spot.finding.reason or "The finding is still open."
        elif "product" in (spot.finding.extra or {}):
            spot.state, spot.note = "inspect", "The statement was removed, the product is the same. Somebody has to confirm that nobody promises this any more."


def _answered(worker: Assessor, spot: Spot) -> Assessment | None:
    wanted = decision_id(spot.occurrence, spot.old.question)
    return next((a for a in worker.assess(spot.occurrence) if a.decision is not None and a.decision.id == wanted), None)


def _verdict(item: Assessment) -> str:
    """The answer of this moment. A stored one of a rule is not repeated but computed again."""
    if item.state == "fresh" and item.decision.method == "structured" and item.ruling is not None:
        return item.ruling.verdict
    return item.decision.verdict


def _judged(store: Store, seen: Captures, spot: Spot, item: Assessment | None, editors: Collection[str]) -> tuple[str, str, str]:
    place, before = store.get(spot.occurrence), store.get(spot.old.occurrence)
    view, path = seen.now(place.source), before.locator.path or before.path
    if place.method in PAIRED:
        return _compared(store, seen, spot, item, editors)
    if before.snapshot is None and (view is None or path not in view.entries):
        return "unread", f"{path} was never captured here. Nobody can see whether it still says this.", ""
    claim = store.get(place.claim)
    if place.state == "removed" or item is not None and item.state == "gone":
        if rule := left_out(view, path):
            return "unread", f"The project file leaves {path} out now ({rule}). Nobody can see whether the page still says it.", ""
        if place.state != "removed" and claim.origin is not None and claim.origin.namespace.startswith("authored:"):
            return "record", f"The page no longer has these words. Change {claim.origin.id} in {claim.origin.namespace.partition(':')[2]} and record that file again.", ""
        if other := moved_to(seen, before, path):
            return "waits", f"The same sentence stands in {other} now.", ""
        return ("gone", "", "") if fewer(seen, before, path) else ("waits", "The page still has the same sentence.", "")
    if item is None:
        return "inspect", "Nothing is linked to the words that stand there now.", ""
    verdict, decision = _verdict(item), item.decision
    words, proof = _reworded(seen, before, item, path), _shown(store, spot) != _shown(store, spot, item)
    if not words and store.get(before.claim).text != item.claim.text:
        return "waits", "The page still has the same sentence.", verdict
    if item.state == "stale":  # What a person or an earlier audit said was about other words or other evidence.
        return "review", f"The former answer no longer holds, and nobody has given a new one ({'; '.join(item.reasons)}).", verdict
    if verdict in WRONG:
        return ("wrong" if words or proof and spot.finding.owner in ("product", "policy") else "waits"), decision.reason, verdict
    proven = verdict == "supported" and spot.old.verdict in ("insufficient", "partial")  # Evidence was all that it lacked.
    if not words and not proof and not proven:
        if spot.old.basis == "imported" and spot.old.verdict in WRONG and not _shown(store, spot):
            return "inspect", "The earlier audit did not say what it had read, so nobody can see here whether something was corrected.", verdict
        return "same", "Neither the words nor the evidence changed. If the finding was wrong, use kazproof review withdraw.", verdict
    if decision.method == WITHDRAWN:
        return "inspect", decision.reason, verdict
    if verdict != "supported":
        return "review", decision.reason, verdict
    if not _standing(item.occurrence):
        return "record", f"Nobody found these words on {path}: “{item.claim.text[:200]}” ({item.occurrence.status}). The page can still say something wrong. Record the words that it has.", verdict
    if spot.old.verdict == "supported":
        return "inspect", "The earlier audit objected to something else than the facts, and no rule checks that.", verdict
    if decision.method in judged.SPOKEN and person(decision.actor) in editors:
        return "own", f"{decision.actor} made the correction and also decided that it is right.", verdict
    if decision.method == judged.METHOD and verdict not in WRONG:  # An AI proves no correction. Whoever verifies it has to look.
        return "inspect", f"Judged by AI: {decision.reason}", verdict
    if who := _relinked(store, spot, item, editors):
        return "own", f"{who} made the correction and also chose the evidence.", verdict
    return "right", decision.reason, verdict


def _standing(place: r.Occurrence) -> bool:
    """Whether the statement was seen on its page. One that an earlier audit put in its own words is known by its lines."""
    return place.status == "resolved" or place.status == "unresolved" and place.locator.start_byte is not None


def _compared(store: Store, seen: Captures, spot: Spot, item: Assessment | None, editors: Collection[str]) -> tuple[str, str, str]:
    """A page that is compared with the one it was made from."""
    for source, page in sorted(_pages(store, spot.old)):
        if rule := left_out(seen.now(source), page):
            return "unread", f"The project file leaves {page} out now ({rule}). Nobody can see whether the pages still differ.", ""
    source, path = _readers(store, spot.old)
    if (view := seen.now(source)) is not None and path not in view.entries and _had(store, spot, source, path):
        return "gone", "", ""
    if item is None or item.decision.method == WITHDRAWN:
        return "inspect", "The project no longer compares this page.", ""
    decision, verdict = item.decision, _verdict(item)
    right = granted(said := said_of(decision), spot.keys)  # A person spoke of this difference, whatever was said about the whole pages.
    before, points = _points(map(store.get, spot.old.evidence)), {k: p for k, p in _points(item.records).items() if standing([p], said)}
    left = [p for k, p in points.items() if k in spot.keys or k not in before and any(_alike(p, before[x]) for x in spot.keys)]
    old, now = _shown(store, spot), _shown(store, spot, item)
    if verdict in WRONG and (not spot.keys or decision.method in judged.SPOKEN and not right or any(not p.open for p in left)):
        own = f"file:{source} {path}"
        told = ". ".join(p.told.rstrip(".") for p in left if not p.open) if decision.method not in judged.SPOKEN else ""
        return ("wrong" if any(own in x and x[own] != old.get(s, {}).get(own) for s, x in now.items()) else "waits"), told or decision.reason, verdict
    if verdict == "insufficient" or decision.method not in judged.SPOKEN and (left or unseen(points.values(), (spot.was.extra or {}).get("difference"), spot.keys)):
        return "review", ". ".join(p.told.rstrip(".") for p in left) or decision.reason, verdict
    if now == old:
        return "same", "Neither of the two pages changed. If the finding was wrong, use kazproof review withdraw.", verdict
    if who := next((x for x in (*([decision.actor] if decision.method in judged.SPOKEN else []), *(said[k]["actor"] for k in spot.keys if k in said)) if person(x) in editors), None):
        return "own", f"{who} made the correction and also decided that it is right.", verdict
    if decision.method == judged.METHOD and verdict not in WRONG and not right:  # An AI proves no correction. Whoever verifies it has to look.
        return "inspect", f"Judged by AI: {decision.reason}", verdict
    return "right", "The page has other differences, but no longer this one." if verdict in WRONG else decision.reason, verdict


def _had(store: Store, spot: Spot, source: str, path: str) -> bool:
    """Whether a page was there when two pages were found to differ. The difference can be that it is missing."""
    return any(x.get(f"file:{source} {path}", ABSENT) != ABSENT for x in _shown(store, spot).values())


def _reworded(seen: Captures, before: r.Occurrence, item: Assessment, path: str) -> bool:
    """Whether the words of the page changed, and not only the record of them. A heading or a condition around a sentence counts too."""
    old, now = seen.store.get(before.claim), item.claim
    if old.text != now.text:
        return fewer(seen, before, path) or _longer(seen, before, now, path)
    if [plain(getattr(old, n)) for n in r.MATERIAL] == [plain(getattr(now, n)) for n in r.MATERIAL]:
        return False
    then, view = seen.then(before), seen.now(before.source)
    return then is not None and (view is None or path not in view.entries or then.entries[path].blob != view.entries[path].blob)


def _longer(seen: Captures, before: r.Occurrence, now: r.Claim, path: str) -> bool:
    """Whether the words of an earlier audit only stand in a longer sentence, and somebody recorded that sentence as the new words. A correction often adds a condition."""
    said, view = seen.store.get(before.claim).text, seen.now(before.source)
    if before.method != "import" or view is None or path not in view.entries or squash(said) not in squash(now.text):
        return False
    return any(present.same(p.text, now.text) for p in present.Today(seen.store, seen.now).longer(view, path, said, before.language) or ())


def _shown(store: Store, spot: Spot, item: Assessment | None = None) -> dict[str, dict[str, Any]]:
    """What the evidence of the old answer showed, or shows now. The line where it stands does not matter. For whole pages this is the content of their files."""
    wanted = {e.selector: e for e in map(store.get, spot.old.evidence)}
    found = wanted.values() if item is None else [e for e in item.records if e.kind == "evidence" and e.selector in wanted]
    result = {}
    for one in found:
        files = {k: v for k, v in one.dependencies.items() if k.startswith("file:")} if store.get(one.selector).form == "counterpart" else {}
        result[one.selector] = files or {"content": one.content_digest}
    if item is None:
        return result
    return {s: result.get(s, x) for s, x in _shown(store, spot).items()}  # Evidence that is no longer linked did not change.


def _links(store: Store, claim: str, question: str, until: int | None = None) -> dict[str, r.Binding]:
    """The newest link to each piece of evidence, or the one of an earlier time."""
    result = {}
    for item in store.referrers(claim, kind="binding", role="claim"):
        known = [b for b in store.history(item.id) if until is None or store.order(b.ref) <= until]
        if known and item.question == question:
            result[item.selector] = known[-1]
    return result


def _defined(store: Store, selector: str, until: int) -> r.Selector:
    """What a selector said at an earlier time."""
    revisions = store.history(selector)
    return next((s for s in reversed(revisions) if store.order(s.ref) <= until), revisions[0])


def _moved(store: Store, selector: str, until: int) -> bool:
    """Whether somebody named another place for the evidence since then."""
    old, now = _defined(store, selector, until), store.get(selector)
    return any(getattr(old, n) != getattr(now, n) for n in PLACE)


def _relinked(store: Store, spot: Spot, item: Assessment, editors: Collection[str]) -> str:
    """Who made the correction and also chose other evidence than before."""
    until, claim = store.order(spot.old.ref), r.split_ref(store.get(spot.old.occurrence).claim)[0]
    before = {s: b for s, b in _links(store, claim, spot.old.question, until).items() if b.role == "decisive"}
    links = _links(store, item.claim.id, spot.old.question)
    chosen = [store.get(s).ref for s in before if _moved(store, s, until)]
    for selector in sorted(before.keys() ^ {s for s, b in links.items() if b.role == "decisive"}):
        link = links.get(selector) or before[selector]
        if link.method not in (DERIVED, judged.METHOD):  # Whoever recorded other words without a link that the former ones had also decided that.
            chosen.append(link.ref if selector in links else item.claim.ref)
    return next((who for ref in chosen if store.order(ref) > until and person(who := store.author(ref)) in editors), "")


# The control -----------------------------------------------------------------------------------------------------

def control(store: Store, project: Project, moment: str, found: Iterable[Spot], *, actor: str) -> None:
    """Put the former state back for a moment and let the same rules judge it. Whatever they do not find there, they have not checked here."""
    groups: dict[tuple[Any, ...], list[Spot]] = defaultdict(list)
    for spot in found:
        if spot.old.basis == "verified":
            groups[frozenset(former(store, spot).items()), frozenset(spot.old.evidence)].append(spot)
        else:  # Nobody can ask a person or an earlier audit again. Their answer stands for the words that it names.
            spot.control, spot.witness = "contradicted", {"reviewed": "a person", judged.BASIS: "an AI"}.get(spot.old.basis, "an earlier audit")
    for (captures, evidence), group in groups.items():
        moved = {s for s in {store.get(e).selector for e in evidence} if any(_moved(store, s, store.order(x.old.ref)) for x in group)}
        for former_place in (False, True) if moved else (False,):
            left = _repeat(store, project, moment, dict(captures), group, moved, former_place, actor)
            if not (group := left):
                break


def _repeat(store: Store, project: Project, moment: str, captures: dict[str, str], group: list[Spot], moved: Collection[str], former_place: bool, actor: str) -> list[Spot]:
    """Judge places in the same captures. Returns those whose evidence was not at its present place then."""
    left = []
    with store.preview():
        with store.change("control", actor=actor, reason="Put a former state back") as change:
            for spot in group:
                _put_back(store, change, spot, moved, former_place)
        worker = assessor(store, project, moment, current=_captured(store, captures))
        for spot in group:
            try:
                item = _answered(worker, spot)
            except (NotFound, IntegrityError) as error:
                spot.control = f"the former state cannot be read any more, {error}"
                continue
            spot.control, spot.elsewhere = _repeated(spot, item), former_place
            if item is not None and any(e.kind == "evidence" and e.selector in moved and e.status != "resolved" for e in item.records):
                left.append(spot)
    return left


def _put_back(store: Store, change: Change, spot: Spot, moved: Collection[str], former_place: bool) -> None:
    """A new place of the evidence stays, because the check of today has to find the mistake. Only if it did not exist then, the former one counts."""
    until, claim = store.order(spot.old.ref), r.split_ref(store.get(spot.old.occurrence).claim)[0]
    then = _links(store, claim, spot.old.question, until)
    for selector, link in _links(store, claim, spot.old.question).items():
        change.save(then.get(selector) or replace(link, role="none"))
    for selector in moved if former_place else ():
        change.save(_defined(store, selector, until))
    for ref in (spot.old.occurrence, *spot.old.evidence, spot.old.ref):
        change.save(store.get(ref))


def _repeated(spot: Spot, item: Assessment | None) -> str:
    if item is None or item.state in ("stale", "gone"):
        return "the former state cannot be judged again" + (f", {'; '.join(item.reasons)}" if item is not None and item.reasons else "")
    verdict = _verdict(item)
    if verdict in WRONG and set(spot.keys) <= _sure(_points(item.records)):
        return "contradicted"
    return f"the check calls the former state {verdict}" if verdict not in WRONG else "the check no longer finds this difference in the former state"


def _captured(store: Store, captures: Mapping[str, str]) -> Callable[[str], View | None]:
    def view(source: str) -> View | None:
        return view_of(store, store.get(captures[source])) if source in captures else current_view(store, source)
    return view


def untested(found: Iterable[Spot]) -> None:
    """A place that looks right counts only if the check found the mistake in the former state."""
    for spot in found:
        if spot.state in DONE and spot.control != "contradicted":
            spot.state, spot.note = "untested", f"{spot.control[:1].upper()}{spot.control[1:]}."


# Around the places -----------------------------------------------------------------------------------------------

def _files(store: Store, found: Iterable[Spot]) -> dict[tuple[str, str], list[Spot]]:
    """Files whose words the cause is about."""
    result: dict[tuple[str, str], list[Spot]] = defaultdict(list)
    for spot in found:
        before = store.get(spot.old.occurrence)
        if before.method not in PAIRED:
            result[before.source, before.locator.path or before.path].append(spot)
    return result


def _since(store: Store, finding: r.Finding) -> int:
    """The event that opened a finding last."""
    revisions = store.history(finding.id)
    return store.order(revisions[_opened(revisions)].ref)


def followers(store: Store, found: Iterable[Spot]) -> tuple[list[r.Finding], list[r.Finding]]:
    """Published pages and versions in other languages that no longer agree since these words were corrected. They have the same mistake for as long as they do not follow.

    The second list has published pages that already belong to another cause.
    """
    near: dict[tuple[str, str], list[Spot]] = defaultdict(list)
    for spot in found:
        for page in _pages(store, spot.old):
            near[page].append(spot)
    said, own = {}, {s.finding.id for s in found}
    free, taken = [], []
    for finding in store.heads("finding"):
        if finding.id in own or finding.status in r.CLOSED or not (members := (finding.extra or {}).get("members")):
            continue
        for decision in map(store.get, finding.decisions):
            for spot in {id(s): s for page in _pages(store, decision) for s in near.get(page, ())}.values():
                if _since(store, finding) <= store.order(spot.old.ref):
                    continue
                words = said.setdefault(id(spot), _words(store, spot))
                shown = _passages(store, decision, members.get(decision.id, ()))
                if any(w in t or t in w for t in shown for w in words):
                    if finding.cause is None:
                        free.append(finding)
                    elif finding.status in WAITS and finding.type.startswith("publication"):
                        taken.append(finding)
    return list({f.id: f for f in free}.values()), list({f.id: f for f in taken}.values())


def _pages(store: Store, decision: r.Decision) -> set[tuple[str, str]]:
    """The page of a statement. For compared pages both of them."""
    place = store.get(decision.occurrence)
    pages = {(place.source, place.locator.path or place.path)}
    if place.method in PAIRED:
        pages |= {(x.source, x.path) for x in (store.get(store.get(e).selector) for e in decision.evidence)}
    return pages


def _readers(store: Store, decision: r.Decision) -> tuple[str, str]:
    """The page with the difference. For a site this is the one that readers get, and not the one that was written."""
    place = store.get(decision.occurrence)
    shown = store.get(store.get(decision.evidence[0]).selector) if place.method == SITE_PAGE and decision.evidence else None
    return (shown.source, shown.path) if shown is not None else (place.source, place.locator.path or place.path)


def _passages(store: Store, decision: r.Decision, keys: Collection[str]) -> set[str]:
    """What two pages say where they differ."""
    seen = (e.observed for e in map(store.get, decision.evidence) if isinstance(e.observed, Mapping) and "points" in e.observed)
    return {t for observed in seen for p in points_of(observed) if not keys or key(p)[:16] in keys for t in (squash(p.text).casefold(), squash(p.shown).casefold()) if t}


def _words(store: Store, spot: Spot) -> set[str]:
    """The former and the new words of a place."""
    if store.get(spot.old.occurrence).method in PAIRED:
        return _passages(store, spot.old, spot.keys)
    return {squash(store.get(store.get(ref).claim).text).casefold() for ref in (spot.old.occurrence, spot.occurrence)}


def others(store: Store, found: Iterable[Spot]) -> list[r.Finding]:
    """Findings of the same kind that nobody added to the cause, such as a copy that appeared later."""
    same = {causes.stated(store, s.was, s.old).key for s in found if store.get(s.occurrence).method not in PAIRED}
    return [f for f in causes.outstanding(store) if f.cause is None and causes.mechanism(store, f).key in same]


def _uncorrected(store: Store, seen: Captures, spot: Spot) -> View | None:
    """The newest capture in which the page still said what was wrong. What stood beside it then was not brought by the correction."""
    before = store.get(spot.old.occurrence)
    path, said, then = before.locator.path or before.path, store.get(before.claim).text, seen.then(before)
    often = max(1, times(then, path, said))
    for ident, _ in reversed(store.captures(before.source)):
        if times(view := view_of(store, store.get(ident)), path, said) >= often:
            return view
    return then


def brought(store: Store, cause: r.Cause, found: Iterable[Spot]) -> list[r.Finding]:
    """New mistakes on the corrected pages. Whatever was wrong there before the correction has nothing to do with it."""
    files, seen, result = _files(store, found), Captures(store), []
    versions: dict[tuple[str, str], list[View]] = {}
    for finding in store.heads("finding"):
        if finding.status not in WAITS or finding.cause == cause.id:
            continue
        for ident in finding.decisions:
            item = store.get(r.split_ref(store.get(ident).occurrence)[0])
            page = item.source, item.locator.path or item.path
            if item.method in PAIRED or page not in files:
                continue
            if page not in versions:
                versions[page] = [v for s in files[page] if (v := _uncorrected(store, seen, s)) is not None]
            said = {store.get(store.get(d.occurrence).claim).text for d in _answers(store, ident) if d.verdict in WRONG}
            if any(times(seen.now(page[0]), page[1], text) for text in said) and any(not any(times(v, page[1], text) for text in said) for v in versions[page]):
                result.append(finding)
                break
    return result


def disagreeing(store: Store, found: Iterable[Spot]) -> list[r.Comparison]:
    """Other documents that contradict the corrected words since the correction. Nobody linked them to evidence, so only the comparison shows them."""
    places: dict[str, int] = {}
    for spot in found:
        places[spot.occurrence] = min(store.order(spot.old.ref), places.get(spot.occurrence, store.order(spot.old.ref)))
    result = []
    for item in comparing.work(store):
        about = [places[i] for i in (item.governing, item.other) if i in places]
        if not about or item.relation in comparing.FIGURES:
            continue
        revisions = store.history(item.id)
        first = max((n + 1 for n, c in enumerate(revisions) if (c.status, c.relation) != (item.status, item.relation)), default=0)
        if store.order(revisions[first].ref) > min(about):
            result.append(item)
    return result


def eased(store: Store, cause: r.Cause, editors: Collection[str]) -> list[tuple[str, str]]:
    """Findings whose severity was lowered last by somebody who made the correction."""
    result = []
    for finding in map(store.get, cause.members):
        revisions = store.history(finding.id)
        last = next((n for n in range(len(revisions) - 1, 0, -1) if revisions[n].severity != revisions[n - 1].severity), 0)
        if last and r.SEVERITIES.index(revisions[last].severity) > r.SEVERITIES.index(revisions[last - 1].severity) and person(who := store.author(revisions[last].ref)) in editors:
            result.append((finding.id, who))
    return result


def snapshots(store: Store, found: Iterable[Spot]) -> tuple[tuple[str, ...], tuple[str, ...]]:
    """The captures that the former and the new answers rest on."""
    before, sources = set(), set()
    for spot in found:
        involved = {store.get(spot.old.occurrence).source, *(store.get(store.get(e).selector).source for e in spot.old.evidence)}
        captures = former(store, spot)
        before |= {captures[s] for s in involved if s in captures}
        sources |= involved
    return tuple(sorted(before)), tuple(sorted(v.id for s in sources if (v := latest_snapshot(store, s)) is not None))


def where(store: Store, decision: r.Decision, *, now: bool = True) -> str:
    """The page that somebody has to look at."""
    if store.get(decision.occurrence).method == SITE_PAGE and decision.evidence:
        source, path = _readers(store, decision)
        return f"{source.partition(':')[2]}/{path}"
    return title(store, r.split_ref(decision.occurrence)[0] if now else decision.occurrence)


def told(store: Store, spot: Spot) -> dict[str, Any]:
    old, now = store.get(spot.old.occurrence), store.get(spot.occurrence)
    paired = now.method in PAIRED
    return {"finding": spot.finding.id, "occurrence": spot.occurrence, "place": where(store, spot.old, now=spot.state != "gone"), "decision": spot.old.ref, "state": spot.state, "note": spot.note, "verdict": spot.verdict, "control": spot.control, "witness": spot.witness,
            "before": "" if paired else store.get(old.claim).text, "after": "" if paired or spot.state == "gone" else store.get(now.claim).text, "differences": list(spot.keys)}
