"""The files of a project with what became of each, and the statements that were read from them, one page of a long list at a time. Looking changes nothing."""
from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Callable, Collection, Iterable, Mapping
from dataclasses import dataclass, field, replace
from datetime import datetime
from pathlib import Path
import threading
from typing import Any, TypeVar

from ..compare import marking
from ..domain import records as r
from ..domain.errors import Incomplete, InvalidInput, NotPermitted
from ..domain.wire import digest, digest_bytes, plain, utc_text
from ..evidence import judged
from ..evidence.links import PAIRED, WITHDRAWN, linked, replaced
from ..evidence.stated import NEEDS_EVIDENCE
from ..evidence.view import View
from ..extract.languages import sought
from ..project import Project, load_project
from ..report.places import split
from ..sources import files, git
from ..sources.manifest import READ, UNKNOWN, Entry, Manifest, diff
from ..storage.store import Clock, Store, system_clock
from . import comparing, extracting, leads, present, settling, upcoming
from .auditing import assessor, lacks
from .capture import current_view, latest_snapshot, pick, read_at, unread
from .following import CHECKS
from .outcome import Outcome, count
from .reader import Quick, quick
from .workspace import located, made, open_store

SHOWN = 10  # of one list inside of an answer
PAGE, MOST = 50, 500  # rows of one answer
STATES = ("refused", "partly", "unknown", "missing", "picture", "empty", "waiting", "read", "other", "left-out")  # what became of a file, first what somebody has to know about
UNSEEN = ("missing", "picture", "empty")  # Nothing went wrong, and somebody has to know it. No check waits for these
CHANGED, OPEN = "changed", "open"  # further reasons to list a file, whatever became of it
TOLD = {"refused": "could not be read", "partly": "read in part", "unknown": "of an unknown kind, so nobody looked at it", "waiting": "not read yet", "read": "read",
        "missing": "not there, although a page leads to it", "picture": "a picture, so nobody read what stands in it", "empty": "nothing stands in it",
        "other": "no document, only looked at if a statement names it", "left-out": "left out by a rule of the project"}
LEADS = {"shown": "shown on", "linked": "named by"}
CHANGES = ("new", "changed", "moved", "gone", "unsure")
NOT_ASKED = "not asked"
_SEEN: dict[tuple[str, int, int], Entry] = {}  # Files that this process already looked at, by place, size and time.
_KEPT = 200_000
_HELD: dict[str, tuple[tuple[Any, ...], Any]] = {}  # the last answers of `once`
_COUNTING: defaultdict[tuple[str, str], threading.Lock] = defaultdict(threading.Lock)  # Two pages that ask for the same at once count it once.
T = TypeVar("T")


# What is on the disk now ------------------------------------------------------------------------------------------

@dataclass
class Now:
    """The files of each source as they are, held against the last capture. `silent` are sources that nobody could look at, with the reason."""

    changes: dict[str, dict[str, tuple[str, str]]] = field(default_factory=dict)  # by source and path: what happened, and the earlier path
    found: dict[str, Manifest] = field(default_factory=dict)
    silent: dict[str, str] = field(default_factory=dict)


def _bare(manifest: Manifest) -> Manifest:
    """Without the text that was read out of a file, which a look does not do."""
    return replace(manifest, entries=tuple(replace(e, transcript=None) for e in manifest.entries))


def apart(old: Manifest | None, new: Manifest) -> dict[str, tuple[str, str]]:
    """What happened to each file that is not the same, and its earlier path if it moved."""
    if old is None:
        return {e.path: ("new", "") for e in new.entries}
    found = diff(old, new)
    single = {"new": found.added, "changed": found.modified, "gone": found.removed, "unsure": found.unknown}
    return {**{p: (what, "") for what, paths in single.items() for p in paths}, **{after: ("moved", before) for before, after in found.renamed}}


def look(project: Project, last: Mapping[str, Manifest], at: datetime) -> Now:
    """Read the files as they are now and store nothing. Published sites and other systems are not asked, and a folder outside of the project only if the operator allowed it."""
    result = Now()
    if len(_SEEN) > _KEPT:
        _SEEN.clear()
    for source in project.sources:
        old = last.get(source.id)
        if source.kind not in ("files", "html", "git"):
            result.silent[source.id] = NOT_ASKED
            continue
        try:
            source = located(project, source, at)
            if source.kind != "git":
                now = files.look(source, project.languages[0], _SEEN)
            elif old is not None and old.revision == git.resolve(source.root, source.revision or "HEAD") and digest(plain(old.policy)) == digest(plain(git.policy_of(source))):
                now = old
            else:
                now = git.capture(source, project.languages[0], digest_bytes)
        except NotPermitted:
            result.silent[source.id] = NOT_ASKED
            continue
        except (Incomplete, InvalidInput) as error:
            result.silent[source.id] = str(error)
            continue
        result.found[source.id] = now
        result.changes[source.id] = apart(None if old is None else _bare(old), _bare(now))
    return result


# What waits for a person ------------------------------------------------------------------------------------------

@dataclass(frozen=True)
class Point:
    """One thing that waits for somebody, with the statements and the documents that it is about."""

    id: str
    kind: str  # `finding`, or one of the questions of `kazproof next`
    grade: str  # how grave a finding is, or what a comparison found
    status: str
    occurrences: tuple[str, ...]
    places: tuple[tuple[str, str], ...]  # source and path
    who: str | None = None  # who said this last, as `kazproof review search` tells it
    stage: str = "question"  # one of `upcoming.STAGES`
    decides: str = ""  # the document that decides, as SOURCE/PATH, if one contradicts it

    @property
    def wire(self) -> dict[str, str | None]:
        return {"id": self.id, "kind": self.kind, "grade": self.grade or None, "status": self.status, "who": self.who}


def _placed(store: Any, idents: Iterable[str], page: str | None = None) -> tuple[tuple[str, str], ...]:
    found = [(o.source, o.locator.path or o.path) for o in map(store.get, idents)]
    if page:
        source, _, path = page.partition(" ")
        found.append((source, path))
    return tuple(dict.fromkeys(found))


def point(store: Store, item: r.Finding | r.Comparison | r.Packet, judge: bool = False) -> Point:
    """With the `judge` on, nothing that only a rule said is a fact."""
    if item.kind == "finding":
        answers = [store.get(d) for d in item.decisions]
        last = judged.by(item, answers)
        said = tuple(dict.fromkeys(r.split_ref(d.occurrence)[0] for d in answers))
        return Point(item.id, "finding", item.severity, item.status, said, _placed(store, said), last if last in (judged.AI, judged.PERSON) else judged.RULES if judged.doubted(item, answers, judge) else None)
    if item.kind == "comparison":
        said = tuple(x for x in (item.other, item.governing) if x)
        return Point(item.id, "comparison", item.relation, item.status, said, _placed(store, said, item.page), judged.AI if item.role == judged.ROLE else judged.RULES if judge and item.status == "open" else None)
    said = tuple(dict.fromkeys(r.split_ref(i)[0] for i in item.items if i.startswith("occ:")))
    return Point(item.id, "recheck", "", item.status, said, _placed(store, said))


def waits(item: r.Finding | r.Comparison | r.Packet) -> bool:
    if item.kind == "finding":
        return upcoming.waits(item)
    if item.kind == "comparison":
        return item.status == "open" and item.relation in comparing.WORK
    return item.purpose == "recheck" and item.status in ("open", "claimed")


@dataclass
class Open:
    """Everything that waits. `kinds` counts it as `kazproof next` and `kazproof inbox` do: findings with one cause are one piece of work."""

    points: list[Point] = field(default_factory=list)
    kinds: dict[str, int] = field(default_factory=dict)

    def begin(self) -> dict[str, Any] | None:
        """With what to begin, as `next` and the list of the window do: the first kind of work of which something waits, and the document that settles most of it."""
        waiting = [p for p in self.points if p.status == "open"]
        if not waiting:
            return None
        stage = min((p.stage for p in waiting), key=upcoming.STAGES.index)
        mine = [p for p in waiting if p.stage == stage]
        many = Counter(p.decides for p in mine if p.decides)
        first = min(many, key=lambda x: (-many[x], x), default="")
        return {"stage": stage, "count": len(mine), "document": first, "places": many[first] if first else 0}

    @property
    def decide(self) -> int:
        """What nobody has decided yet, as `kazproof review search` counts it. The rest are findings in the corrections: confirmed ones, and corrected ones that nobody has verified."""
        return sum(p.status == "open" for p in self.points)

    def grades(self, kind: str, order: Iterable[str]) -> dict[str, int]:
        found = Counter(p.grade for p in self.points if p.kind == kind)
        return {k: found[k] for k in order if found[k]}


def _document(store: Store, ident: str | None) -> str:
    return "/".join((o.source.partition(":")[2], o.locator.path or o.path)) if ident and (o := store.get(ident)) else ""


def _decides(store: Store, item: r.Finding) -> str:
    """The document behind a finding: the one that tells which of two languages is right, or the first evidence that is a statement."""
    if governing := ((item.extra or {}).get(settling.MARK) or {}).get("governing"):
        return (split(governing[0], "en") or (governing[0], ""))[0]
    for ref in (e for d in item.decisions for e in store.get(d).evidence):
        if statement := store.get(store.get(ref).selector).statement:
            return _document(store, statement)
    return ""


def waiting(store: Store, project: Project) -> Open:
    return once(f"waiting {project.judge}", store, lambda known: _waiting(known, project))


def _waiting(store: Store, project: Project) -> Open:
    store = quick(store)
    known = store.memory(f"points {project.judge}")
    kinds = Counter(kind for _, kind, _ in upcoming.cause_rows(store))
    points = [replace(point(store, f, project.judge), stage=upcoming.finding_stage(store, store.today, f), decides=_decides(store, f)) for status in r.STATUSES if status not in (*r.IDLE, "deferred") for f in map(store.get, store.lookup("status", status, kind="finding"))]
    for ident, item in upcoming.queue(store, assessor(store, project, moment_of(store) or utc_text(project.as_of)), project.judge):
        kinds[item.kind] += 1
        if item.kind == "comparison":
            if ident not in known:
                found = replace(point(store, store.get(ident), project.judge), stage=item.stage, decides=_document(store, item.governing) if item.stage == "rule" else "")
                known[ident] = found.occurrences, found
            points.append(known[ident][1])
            continue
        points.append(Point(ident, item.kind, "", "open", (item.occurrence,), _placed(store, (item.occurrence,)), stage=item.stage))
    return Open(points, {k: kinds[k] for k in upcoming.KINDS if kinds[k]})


def moment_of(store: Store) -> str | None:
    """The time that the last whole check judged for."""
    return found.stats["moment"] if (found := store.latest(*CHECKS)) else None


def once(name: str, store: Store, count_: Callable[[Any], T]) -> T:
    """The same history gives the same answer. So a window that asks for one page after the other does not count tens of thousands of records each time.
    `count_` gets the workspace as a `Quick`, so after a decision only what is new has to be read."""
    key = (str(store.root), store.last_event(), str(store.mark), moment_of(store), [x.id for x in store.runs(limit=1)])  # A check can find nothing new and still count by another switch.
    with _COUNTING[name, str(store.root)]:
        if (held := _HELD.get(name)) is None or held[0] != key:
            reader = Quick(store)
            held = _HELD[name] = key, count_(reader)
            reader.share()
    return held[1]


# Files and what became of them ------------------------------------------------------------------------------------

@dataclass
class File:
    source: str
    path: str
    state: str
    entry: Entry | None = None
    coverage: str = ""  # ID of the record that tells what was read
    rule: str = ""  # that left it out
    change: str = ""
    before: str = ""
    statements: int = 0
    open: int = 0  # what waits for a person here
    pages: tuple[str, ...] = ()  # that show this picture or lead to this missing file
    decides: bool = False  # a rule names its source as what decides


def _state(view: View, path: str, entry: Entry, cover: str, reading: bool, bare: bool = False, worn: Collection[str] = ()) -> str:
    """`bare` tells that the reader found nothing in it, and `worn` are pictures that only dress a site."""
    if entry.status not in READ:
        return "refused"
    if reading and view.is_document(path) and (entry.size == 0 or cover == "checked" and bare):
        return "empty"
    if cover:
        return {"checked": "read", "partial": "partly", "inaccessible": "refused"}[cover]
    if view.is_document(path) or view.is_foreign(path):
        return "waiting" if reading else "other"
    if reading and leads.is_picture(view, path) and path not in worn:
        return "picture"
    return "unknown" if entry.media_type == UNKNOWN and entry.size != 0 else "other"


def views_of(store: Store | None, project: Project) -> dict[str, View]:
    return {s.id: view for s in project.sources if (view := current_view(store, r.named_id("source", s.id))) is not None} if store else {}


def every(store: Store | None, project: Project, views: Mapping[str, View], now: Now | None, points: Iterable[Point] = ()) -> list[File]:
    """Every file of every source in the order of the project file, also what was left out and what is only on the disk."""
    store = quick(store) if store else None
    covers: dict[tuple[str, str], tuple[str, str, bool]] = {}
    led = leads.known(store, extracting.METHOD_COVERAGE) if store else {}
    numbers: Counter[tuple[str, str]] = Counter()
    if store:
        for ident, source, path, status, bare in store.values("coverage", "source", "path", "status", "extra.empty", method=extracting.METHOD_COVERAGE):
            if status != "not_inspected":
                covers[source, path] = ident, status, bool(bare)
        for _, source, path, place, state, method in store.values("occurrence", "source", "path", "locator.path", "state", "method"):
            if state != "removed" and method not in PAIRED:
                numbers[source, place or path] += 1
    reading = {source for source, _ in covers}
    open_ = Counter(place for p in points for place in p.places)
    result = []
    for source in project.sources:
        ident, view, disk = r.named_id("source", source.id), views.get(source.id), now.found.get(source.id) if now else None
        changes = dict(now.changes.get(source.id, {})) if now else {}
        reads, rows = source.role in extracting.ROLES or ident in reading, []
        decides, mine = any(source.id in rule.authority for rule in project.rules), led.get(ident, leads.Leads())
        worn = leads.worn(view, mine) if view and reads and any((e.media_type or "").startswith("image/") for e in view.entries.values()) else ()
        for path, entry in view.entries.items() if view else ():
            cover, (change, before) = covers.get((ident, path), ("", "", False)), changes.pop(path, ("", ""))
            rows.append(File(source.id, path, _state(view, path, entry, cover[1], reads, cover[2], worn), entry, cover[0], "", change, before, numbers[ident, path], open_[ident, path], mine.showing(path), decides))
        fresh = disk.by_path() if disk and changes else {}
        for path, (change, before) in changes.items():  # On the disk and in no capture yet.
            entry = fresh[path]
            rows.append(File(source.id, path, "waiting" if entry.status in READ else "refused", entry, change=change, before=before))
        there = {x.path for x in rows}  # Also what somebody added since the capture.
        rows += [File(source.id, path, "missing", pages=tuple(pages), decides=decides) for path, pages in (leads.lost(view, mine).items() if view and reads else ()) if path not in there]
        listed = view.manifest if view else disk
        rows += [File(source.id, x.path, "left-out", rule=x.rule) for x in (listed.ignored if listed else ())]
        result += sorted(rows, key=lambda x: x.path)
    return result


def unseen(store: Store, views: Mapping[str, View], deciding: Collection[str]) -> list[File]:
    """What somebody has to know about the files of these captures although nothing went wrong, and the documents that decide and that nobody read. For a report, which knows its captures and has no project file."""
    covers = {(source, path): (status, bool(bare)) for _, source, path, status, bare in store.values("coverage", "source", "path", "status", "extra.empty", method=extracting.METHOD_COVERAGE) if status != "not_inspected"}
    led, reading, result = leads.known(store, extracting.METHOD_COVERAGE), {source for source, _ in covers}, []
    for name, view in sorted(views.items()):
        ident = r.named_id("source", name)
        if ident not in reading and store.get(ident).role not in extracting.ROLES:
            continue
        mine, decides = led.get(ident, leads.Leads()), name in deciding
        worn = leads.worn(view, mine) if any((e.media_type or "").startswith("image/") for e in view.entries.values()) else ()
        for path, entry in view.entries.items():
            cover, bare = covers.get((ident, path), ("", False))
            state = _state(view, path, entry, cover, True, bare, worn)
            if state in UNSEEN or decides and state in ("refused", "partly", "unknown"):
                result.append(File(name, path, state, entry, pages=mine.showing(path), decides=decides))
        result += [File(name, path, "missing", pages=tuple(pages), decides=decides) for path, pages in leads.lost(view, mine).items()]
    return sorted(result, key=lambda x: (x.source, x.path))


def _why(store: Store | None, item: File) -> list[dict[str, str]]:
    """Why a file was not read, or not all of it."""
    if item.state == "left-out":
        return [{"at": "", "reason": "left_out", "detail": item.rule}]
    if item.entry is not None and item.entry.status not in READ:
        return [{"at": "", "reason": item.entry.status, "detail": item.entry.detail}]
    if item.state in UNSEEN and item.pages:
        return [{"at": "", "reason": "shown" if item.state == "picture" else "linked", "detail": x} for x in item.pages]
    if store and item.coverage and item.state in ("partly", "refused"):
        return [{"at": g.subject, "reason": g.reason, "detail": g.detail} for g in store.get(item.coverage).inaccessible]
    return []


def unheard(row: Mapping[str, Any]) -> str:
    """What is lost with a document that decides and that nobody read. A page can say something else than it, and no list would show that."""
    if not row["decides"]:
        return ""
    if row["state"] == "partly":
        return "It is among the documents that decide. What was not read of it was not compared with any page"
    return "It is among the documents that decide. What it says was not compared with any page" if row["state"] in ("refused", "unknown", "picture") else ""


def wire(store: Store | None, item: File) -> dict[str, Any]:
    why, entry = _why(store, item), item.entry
    return {"source": item.source, "path": item.path, "state": item.state, "why": why[:SHOWN], "more": max(0, len(why) - SHOWN), "language": entry.language if entry else None, "size": entry.size if entry else None,
            "media_type": entry.media_type if entry else None, "change": item.change or None, "before": item.before or None, "statements": item.statements, "open": item.open, "decides": item.decides}


def sources(store: Store | None, project: Project, views: Mapping[str, View], rows: Iterable[File], now: Now | None) -> list[dict[str, Any]]:
    """Each source with what became of its files, and what could not be read of it as a whole."""
    counts: dict[str, Counter[str]] = defaultdict(Counter)
    for item in rows:
        counts[item.source][item.state] += 1
    result = []
    for source in project.sources:
        ident, view, silent = r.named_id("source", source.id), views.get(source.id), now.silent.get(source.id, "") if now else ""
        snapshot = latest_snapshot(store, ident) if store else None
        gaps = [{"subject": g.subject, "reason": g.reason, "detail": g.detail} for g in (view.manifest.gaps if view else ()) if g.subject == "*" or g.subject.endswith("/")]
        if silent not in ("", NOT_ASKED):
            gaps.append({"subject": source.id, "reason": "source_unavailable", "detail": silent})
        elif store and (mark := unread(store, ident)):
            gaps.append({"subject": source.id, "reason": mark.reason, "detail": mark.detail})
        result.append({"source": source.id, "role": source.role, "kind": source.kind, "owner": source.owner, "approval": source.approval, "captured": read_at(store, snapshot) if snapshot else None,
                       "files": {k: counts[source.id][k] for k in STATES if counts[source.id][k]}, "gaps": gaps, "asked": silent != NOT_ASKED})
    return result


def counts_line(found: Mapping[str, int]) -> str:
    return ", ".join(f"{n} {k}" for k, n in found.items())


def _page(limit: int, skip: int) -> None:
    if not 1 <= limit <= MOST or skip < 0:
        raise InvalidInput(f"--limit expects a number from 1 to {MOST}, and --skip one from 0")


def _within(path: str, asked: str | None) -> bool:
    """A document by its path, or every document below a folder."""
    return asked is None or path == asked or path.startswith(f"{asked.rstrip('/')}/")


def documents(config: Path, *, source: str | None = None, path: str | None = None, states: Iterable[str] = (), find: str = "", limit: int = PAGE, skip: int = 0, compare: bool = False, state_dir: Path | None = None,
              permissions: Path | None = None, clock: Clock = system_clock) -> Outcome:
    """One page of the files. Without `states` everything but what is no document or was left out. `compare` also holds them against the disk, and for one `path` everything that waits there is named."""
    _page(limit, skip)
    chosen, words = frozenset(states), sought(find)
    project = load_project(config, state_dir=state_dir, permissions=permissions)
    names = {s.id for s in pick(project, [source] if source else [])}

    def fits(item: File, wanted: frozenset[str]) -> bool:
        return item.state in wanted or CHANGED in wanted and bool(item.change) or OPEN in wanted and item.open > 0

    def answer(store: Store | None) -> dict[str, Any]:
        views = views_of(store, project)
        now, points = look(project, {k: v.manifest for k, v in views.items()}, clock()) if compare else None, waiting(store, project).points if store else []
        known = [x for x in every(store, project, views, now, points) if x.source in names and _within(x.path, path)]
        found = [x for x in known if words in sought(x.path)]
        rows = [x for x in found if (fits(x, chosen) if chosen else path is not None or x.state not in ("other", "left-out"))]
        page = rows[skip:skip + limit]
        shown = [{**wire(store, x), **({"points": [p.wire for p in points if (r.named_id("source", x.source), x.path) in p.places][:MOST]} if path is not None else {})} for x in page]
        return {"documents": shown, "total": len(rows), "left": max(0, len(rows) - skip - len(page)), "counts": {k: n for k in (*STATES, CHANGED, OPEN) if (n := sum(fits(x, frozenset((k,))) for x in found))},
                "sources": [x for x in sources(store, project, views, known, now) if x["source"] in names], "workspace": store is not None}
    if made(project):
        with open_store(project, clock=clock) as store:
            result = answer(store)
    else:
        result = answer(None)
    lines = [count(result["total"], "document") + (f"  ({counts_line(result['counts'])})" if result["counts"] else "")]
    for row in result["documents"]:
        lines.append(f"  {row['source']}/{row['path']}  {TOLD[row['state']]}" + (f", {row['change']} since the last capture" if row["change"] else "") + (f"  {count(row['statements'], 'statement')}" if row["statements"] else "") + (f", {row['open']} waiting for a person" if row["open"] else ""))
        lines += [f"    {' '.join(x for x in (LEADS.get(w['reason'], ''), w['at'], w['detail'] or w['reason']) if x)}" for w in row["why"][:3]] + ([f"    {said}"] if (said := unheard(row)) else [])
    if result["left"]:
        lines.append(f"{result['left']} more, go on with --skip {skip + len(result['documents'])}")
    lines += [f"  {x['source']} ({g['reason']}) {g['detail']}".rstrip() for x in result["sources"] for g in x["gaps"]]
    trouble = any(result["counts"].get(k) for k in ("refused", "partly", "unknown", "waiting", CHANGED)) or any(x["gaps"] for x in result["sources"])
    return Outcome("documents", result, lines, completeness="unknown" if not result["workspace"] else "partial" if trouble else "complete", suppressed=result["left"])


# Statements -------------------------------------------------------------------------------------------------------

def _weighty(store: Store, places: Collection[str]) -> frozenset[str]:
    """Those of the places whose statement costs somebody something if it is wrong, as `standing` counts them. KazProof compares exactly these, so where it found no document that decides, a person looks at them first."""
    of = {i: r.split_ref(claim)[0] for i, claim in quick(store).values("occurrence", "claim") if i in places}
    said = comparing.tellings(store, of.values())
    return frozenset(i for i, claim in of.items() if said[claim])


def _answers(store: Store, places: Collection[str]) -> dict[str, list[dict[str, str]]]:
    """What was decided about these statements."""
    found: dict[str, list[dict[str, str]]] = defaultdict(list)
    store = quick(store)
    past = replaced(store)
    for ident, occurrence, question, verdict, method, basis in store.values("decision", "occurrence", "question", "verdict", "method", "basis"):
        if ident not in past and method != WITHDRAWN and (place := r.split_ref(occurrence)[0]) in places:
            found[place].append({"decision": ident, "question": question, "verdict": verdict, "method": method, "basis": basis})
    return found


def _ordered(store: Any) -> list[tuple[str, str, int, str, str]]:
    """Every statement of a document in reading order: source, page, place, ID and what it says."""
    return sorted((at, place or page, -1 if byte is None else byte, ident, r.split_ref(claim)[0])
                  for ident, claim, at, page, place, byte, state, method in store.values("occurrence", "claim", "source", "path", "locator.path", "locator.start_byte", "state", "method") if state != "removed" and method not in PAIRED)


def statements(config: Path, *, source: str | None = None, path: str | None = None, disposition: str | None = None, lacking: str | None = None, find: str = "", limit: int | None = None, skip: int = 0, state_dir: Path | None = None) -> Outcome:
    """What was recorded on the pages, in reading order. Everything, or one page of a long list."""
    _page(1 if limit is None else limit, skip)
    project, words = load_project(config, state_dir=state_dir), sought(find)
    names = {r.named_id("source", s.id): s.id for s in pick(project, [source] if source else [])}
    with open_store(project) as store:
        claims = {i: (kind, text) for i, kind, text in quick(store).values("claim", "disposition", "text")} if disposition or words else {}
        bare = once(f"lacking {lacking}", store, lambda known: lacks(known, lacking)) if lacking else None
        beside = comparing.beside(store) if lacking == "agrees" else {}
        if lacking == "agrees":
            bare = bare & beside.keys()  # Somebody can answer between these two looks.

        def fits(claim: str) -> bool:
            return not claims or disposition in (None, claims[claim][0]) and words in sought(claims[claim][1])
        weighty = _weighty(store, bare) if lacking == "evidence" else frozenset()  # What gives a value, denies something or names a duty comes first. Greetings and explanations can wait.
        keys = [ident for at, page, _, ident, claim in once("order", store, _ordered) if at in names and _within(page, path) and (bare is None or ident in bare) and fits(claim)]
        keys.sort(key=lambda x: bool(weighty) and x not in weighty)  # The order of reading stays in both parts.
        shown = keys[skip:] if limit is None else keys[skip:skip + limit]
        answers, open_ = _answers(store, frozenset(shown)), defaultdict(list)
        for item in waiting(store, project).points:
            for place in item.occurrences:
                open_[place].append(item.wire)
        today = present.newest(store)
        rows = [_statement(store, today, names, store.get(ident), answers.get(ident, []), open_.get(ident, [])) for ident in shown]
        near = comparing.nearest(store) if lacking == "evidence" else {}
        for row in rows if near else ():
            if row["occurrence"] in near:
                rule, score = near[row["occurrence"]]
                row["closest"] = {**{k: v for k, v in comparing.place(store, rule).items() if k in ("source", "path", "line", "at", "text", "language")}, "score": plain(score)}
        stated = sum(x in weighty for x in keys)
        for row in rows if lacking == "evidence" else ():
            row["stated"] = row["occurrence"] in weighty
        for row in rows if beside else ():
            pair = beside[row["occurrence"]]
            found = comparing.place(store, pair.governing)
            other = {**{k: v for k, v in found.items() if k in ("source", "path", "line", "at", "text", "language")}, "place": comparing.at(found)}
            row["pieces"], other["pieces"] = marking.beside(row["text"], row["language"], other["text"], other["language"])
            row["agrees_with"] = {"comparison": pair.id, "seen": pair.ref, "relation": pair.relation, "confirmed": pair.status == "accepted", **other}
    lines, page = [count(len(keys), "statement")], None
    for row in rows:
        if page != (row["source"], row["path"]):
            page = (row["source"], row["path"])
            lines += ["", f"{row['source']}/{row['path']}"]
        whole = None if "agrees_with" in row else 160  # Whoever compares two sentences needs both to their end.
        lines.append(f"  {row['line'] or row['at'] or '-'}  {row['disposition']}  {row['text'][:whole]}")
        lines += [f"      {x}" for x in (present.told(row["today"]) if "today" in row else ())]
        if other := row.get("agrees_with"):
            lines.append(f"      {'has the same words as' if other['relation'] == 'same' else 'agrees with'} {comparing.at(other)}  {other['text']}")
        if near_ := row.get("closest"):
            lines.append(f"      nearest that decides {comparing.at(near_)}  {near_['text'][:160]}. KazProof could not tell whether both speak of the same thing")
        waits_ = "" if not other else "confirmed, the next check takes it into account" if other["confirmed"] else f"{other['comparison']}, waits for somebody who compares both sentences"
        lines.append(f"      {row['claim']}  {waits_ or (count(row['evidence'], 'piece') + ' of evidence' if row['evidence'] else 'no evidence' if row['disposition'] in NEEDS_EVIDENCE else row['why'])}")
    left = max(0, len(keys) - skip - len(rows))
    if left:
        lines += ["", f"{left} more, go on with --skip {skip + len(rows)}"]
    pairs = [beside[x] for x in keys] if lacking == "agrees" else []
    confirmed = {"confirmed": sum(x.status == "accepted" for x in pairs), "same": sum(x.status != "accepted" and x.relation == "same" for x in pairs)} if lacking == "agrees" else {"stated": stated} if lacking == "evidence" else {}
    if lacking == "evidence" and stated:
        lines[0] += f". {stated} of them hold a value, a denial or a duty and stand first. KazProof compares these and does not understand every wording, so look whether a document that decides says otherwise"
    return Outcome("statements", {"statements": rows, "total": len(keys), "left": left, **confirmed}, lines, suppressed=left)


def _statement(store: Store, today: present.Today, names: Mapping[str, str], occurrence: r.Occurrence, answers: list[dict[str, str]], open_: list[dict[str, str | None]]) -> dict[str, Any]:
    claim = store.get(occurrence.claim)
    return {"source": names[occurrence.source], "path": occurrence.locator.path or occurrence.path, "line": occurrence.locator.line, "at": occurrence.locator.inside, "place": f"{names[occurrence.source]}/{occurrence.locator.label() if occurrence.locator.path else occurrence.path}", "byte": occurrence.locator.start_byte, "occurrence": occurrence.id,
            "claim": claim.id, "text": claim.text, "language": occurrence.language, "disposition": claim.disposition, "why": (claim.extra or {}).get("why", ""),
            "context": list(claim.context), "scope": plain(claim.scope), "predicate": plain(claim.predicate), "modality": claim.modality,
            "polarity": claim.polarity, "quantifier": claim.quantifier, "conditions": list(claim.conditions), "exceptions": list(claim.exceptions),
            "parent": claim.parent, "order": claim.order, "status": occurrence.status, "state": occurrence.state, "method": occurrence.method,
            "evidence": len(judged.here(linked(store, claim.id), occurrence.id)), "answers": answers, "open": open_, **today.beside(occurrence)}
