"""Find one piece of review work among thousands: by its kind, state, document, language or words. Looking changes nothing."""
from __future__ import annotations

from collections import Counter
from collections.abc import Callable, Container, Iterable, Iterator, Mapping
from dataclasses import dataclass
from itertools import chain
from pathlib import Path
from typing import Any

from ..compare.values import show
from ..domain import records as r
from ..domain.errors import InvalidInput, KazProofError
from ..domain.wire import digest
from ..evidence import judged
from ..evidence.links import PAIRED, decisions
from ..evidence.points import key, points_of, written
from ..extract.text import fold
from ..project import Project, load_project
from ..storage.store import Clock, Store, system_clock
from . import comparing, judge_seen, present, reviewing, upcoming
from .auditing import ENGINE, assessor, evaluated, inputs, standing
from .outcome import Outcome, count
from .policy import moment_of
from .reader import quick
from .tracing import title
from .workspace import open_store

TOLD = {present.STANDS: "Its sentence still stands there", present.CHANGED: "Its sentence is not on the page now", present.GONE: "The page is not in the source now", present.UNREAD: "Nobody can tell whether its sentence still stands there"}
DECIDED = "decided"  # what a person answered about a statement and its evidence
KINDS = ("finding", *reviewing.KINDS, DECIDED)
STATES = ("waiting", "confirmed", "corrected", "deferred", "accepted", "answered", "uncompared", "closed")
# A finding that somebody confirmed waits for its correction and no longer for an answer.
FINDINGS = {"open": "waiting", "triaged": "confirmed", "proposed": "confirmed", "applied": "confirmed", "awaiting_verification": "corrected", "deferred": "deferred", "accepted": "accepted", "uncompared": "uncompared", "closed": "closed", "withdrawn": "closed"}
FACETS = ("kind", "severity", "state", "owner", "source", "document", "language", "judged")
JUDGED = ("waiting", "ai", "disagree", "nothing", "person")  # nobody but a rule has looked, the judge said it, against the rules, without proof for or against, and what a person said
ASKED = ("comparison", "undecided", "uncertain", "unclassified")  # questions that only rules have looked at
SHOWN, MOST = 20, 200
LISTED = 300  # documents that a list for choosing one can hold


def _side(store: Any, ident: str) -> dict[str, Any]:
    item = store.get(ident)
    return {"occurrence": item.id, "source": item.source.partition(":")[2], "path": item.locator.path or item.path, "place": title(store, item.id), "language": item.language, "text": store.get(item.claim).text}


def _read_from(store: Any, item: r.Decision) -> Iterator[tuple[str, str]]:
    """The documents behind an answer."""
    for ref in item.evidence:
        selector = store.get(store.get(ref).selector)
        yield selector.source.partition(":")[2], selector.path


def named(evidence: Iterable[r.Evidence], finding: r.Finding | None = None, answer: str = "") -> list[tuple[r.Evidence, Any]]:
    """The differences of two whole pages, and of them only those that a finding is about."""
    members = ((finding.extra or {}).get("members") or {}).get(answer) if finding else None
    return [(e, p) for e in evidence if isinstance(e.observed, Mapping) and "points" in e.observed for p in points_of(e.observed) if members is None or key(p)[:16] in members]


def at_line(current: Callable[[str], Any], source: str, path: str, line: int | None) -> str:
    """Where a difference of two pages stands. Nobody finds line 32 of a PDF, so its page is named. `current` gives the newest capture of a source, which a list reads only once."""
    if not line or (view := current(source)) is None or path not in view.entries:
        return ""
    try:
        return view.at_line(path, line)
    except KazProofError:  # What was read may not be shown any more.
        return ""


def pages_of(store: Any, today: present.Today, answer: r.Decision, finding: r.Finding | None = None) -> dict[str, Any]:
    """What the first difference of two pages shows on both sides."""
    found = named([store.get(e) for e in answer.evidence], finding, answer.id)
    if not found:
        return {"page": True}
    one, first = next(((e, p) for e, p in found if p.kind != "unread"), found[0])
    said = first.kind != "unread"  # That tells what was not compared, and neither page says it.
    selector = store.get(one.selector)
    source, path = selector.source.partition(":")[2], (one.locator.path if one.locator else None) or selector.path
    at = at_line(today.view, selector.source, path, first.line)
    return {"page": True, "aspects": list(dict.fromkeys(p.kind for _, p in found)), "shown": first.shown if said else "",
            "against": {"source": source, "path": path, "language": "", "text": written(first) if said else "", "place": f"{source}/{path}{'' if at.startswith(':') or not at else ' '}{at}"}}


def _entry(kind: str, ident: str, side: Mapping[str, Any], *, state: str, status: str, question: str | None, reason: str, documents: Iterable[tuple[str, str]] = (), **more: Any) -> dict[str, Any]:
    return {"id": ident, "kind": kind, "relation": None, "state": state, "status": status, "severity": None, "owner": None, **side, "question": question, "reason": reason, "against": None, "places": 1, "suggestions": 0, "disputed": False, "by": None, "at": None, "page": False, "earlier": False, "number": None, "became": None, "said": "", "today": "", "aspects": [], "shown": "", "stage": "question", "judged": None, "doubted": False,
            "documents": list(dict.fromkeys([f"{side['source']}/{side['path']}", *(f"{s}/{p}" for s, p in documents)])), **more}


def _said_by(store: Any, answer: r.Decision) -> dict[str, Any] | None:
    """What the first evidence says: another statement, or a value with its name."""
    for ref in answer.evidence:
        one = store.get(ref)
        selector = store.get(one.selector)
        if selector.statement == r.split_ref(answer.occurrence)[0]:
            continue  # A sentence is no proof against itself.
        if selector.statement:
            return {k: v for k, v in _side(store, selector.statement).items() if k != "occurrence"}
        if selector.form in r.VALUES and one.observed is not None and not isinstance(one.observed, Mapping):
            source, path = selector.source.partition(":")[2], (one.locator.path if one.locator else None) or selector.path
            return {"source": source, "path": path, "language": "", "text": f"{selector.key or selector.id} = {show(one.observed)}", "place": f"{source}/{one.locator.label()}" if one.locator and one.locator.path else f"{source}/{path}"}
    return None


def _became(store: Any, today: present.Today, item: r.Finding, answers: Iterable[r.Decision]) -> dict[str, Any]:
    """What an earlier audit called this finding, which sentence it had read, and what stands there now."""
    places = [store.get(i) for i in dict.fromkeys(r.split_ref(a.occurrence)[0] for a in answers)]
    said = [today.said(o.id) for o in places]
    found = [today.of(o, x) for o, x in zip(places, said)]
    now = present.whole(found)
    first = next(n for n, x in enumerate(found) if x.became == now)
    return {"earlier": True, "number": item.origin.id, "became": now, "said": said[first], "today": found[first].text if found[first].near else ""}  # A list has no room to say that a sentence is not like the old one.


def _finding(store: Any, item: r.Finding, today: present.Today, judge: bool = True) -> dict[str, Any]:
    answers = [store.get(d) for d in item.decisions]
    first = (item.extra or {}).get("shows")
    told = next((a for a in answers if a.id == first), answers[0])
    side = _side(store, r.split_ref(told.occurrence)[0])
    whole = store.get(side["occurrence"]).method in PAIRED  # Such a finding is about a difference of two pages, and nobody wrote the statement that they agree.
    return _entry("finding", item.id, stage=upcoming.finding_stage(store, today, item), side={**side, **({"text": item.title} if whole or item.origin else {})}, state=FINDINGS[item.status], status=item.status, question=told.question, reason=item.actual or told.reason, judged=judged.by(item, answers), doubted=judged.doubted(item, answers, judge), severity=item.severity if item.status != "withdrawn" else None, owner=item.owner, **(_became(store, today, item, answers) if item.origin else {}),
                  places=len({r.split_ref(a.occurrence)[0] for a in answers}), documents=[*_read_from(store, told), *((s["source"], s["path"]) for a in answers for s in [_side(store, r.split_ref(a.occurrence)[0])])], **(pages_of(store, today, told, item) if whole else {"against": _said_by(store, told)}))


def _now(store: Any, today: present.Today, place: str) -> dict[str, Any]:
    """What the page says in place of a recorded sentence that it does not have now."""
    item = store.get(place)
    found = today.beside(item)
    return {"became": found["today"]["became"], "said": store.get(item.claim).text, "today": found["today"]["text"] if found["today"]["near"] else ""} if found else {}


@dataclass
class Entry:
    """One piece with what it can be chosen by. What a person reads of it is only put together if it is shown or if somebody looks for words, because two documents can differ in many thousands of places."""

    id: str
    state: str
    stage: str  # one of `upcoming.STAGES`
    earlier: bool
    values: dict[str, tuple[str, ...]]
    make: Callable[[Any], dict[str, Any]]  # from the workspace
    words: str | None = None
    say: Callable[[Any], str] | None = None  # its words, without putting it together

    def said(self, store: Any) -> str:
        if self.words is None:
            self.words = self.say(store) if self.say else _words(self.make(store))
        return self.words


def _whole(item: dict[str, Any]) -> Entry:
    return Entry(item["id"], item["state"], item["stage"], item["earlier"], _values(item), lambda store: item, _words(item))


def _apart(store: Any, ident: str, item: reviewing.Question, judge: bool) -> tuple[Iterable[str], Entry]:
    """Two statements that differ, or one that lacks something, and the places that it rests on."""
    pair = store.get(ident)
    sides = [store.get(i) for i in (item.occurrence, pair.governing, pair.other, pair.also) if i]
    documents = tuple(dict.fromkeys(f"{o.source.partition(':')[2]}/{o.locator.path or o.path}" for o in sides))
    values = {"kind": (item.kind, item.relation), "state": STATES[:1], "severity": (), "owner": (), "source": tuple(dict.fromkeys(x.partition("/")[0] for x in documents)), "document": documents, "language": (sides[0].language,), "judged": _marks(store, ident, item.kind, "", False, STATES[0], judge)[1]}
    return tuple(o.id for o in sides), Entry(ident, STATES[0], item.stage, False, values, lambda store: _sort(store, _question(store, ident, reviewing.row_of(store, ident), store.today), judge), None, lambda store: _apart_said(store, ident, documents))


def _apart_said(store: Any, ident: str, documents: Iterable[str]) -> str:
    """What `_words` finds in such a piece."""
    pair = store.get(ident)
    side, other = pair.other or pair.governing, pair.governing if pair.other else None
    now, item = _now(store, store.today, side), store.get(side)
    against = [store.get(store.get(other).claim).text, comparing.spot(store, other)] if other else ["", ""]
    return fold(" ".join((ident, "", store.get(item.claim).text, now.get("said", ""), now.get("today", ""), "", title(store, side), pair.reason, "", *against, *documents)))


def _question(store: Any, ident: str, row: Mapping[str, Any], today: present.Today) -> dict[str, Any]:
    more: dict[str, Any] = {}
    side = _side(store, row["occurrence"])
    if pair := row.get("comparison"):
        sides = [pair[n] for n in ("governing", "other", "also") if pair[n]]
        other = pair["governing"] if pair["other"] else None
        more = {"relation": pair["relation"], "against": {k: other[k] for k in ("source", "path", "language", "text")} | {"place": comparing.at(other)} if other else None, "documents": [(s["source"], s["path"]) for s in sides], "aspects": list(dict.fromkeys(d["aspect"] for d in pair["differences"]))}
    elif row["question"]:
        found = store.find(reviewing.decision_id(row["occurrence"], row["question"]))
        more = {"documents": list(_read_from(store, found)) if found else [], **(pages_of(store, today, found) if found and store.get(side["occurrence"]).method in PAIRED else {})}
    return _entry(row["kind"], ident, side, stage=upcoming.row_stage(row), state="waiting", status="open", question=row["question"], reason=row["reason"], suggestions=len(row["suggestions"]), disputed=row["disputed"], by=row["decided_by"], **_now(store, today, row["occurrence"]), **more)


def _answered(store: Any, known: Container[str], today: present.Today) -> Iterator[dict[str, Any]]:
    """What people and the judge said, so that somebody can come back to it."""
    for item in store.heads("comparison", status=("accepted", "dismissed")):
        sides = [_side(store, i) for i in (item.other, item.governing) if i]
        against = {k: sides[1][k] for k in ("source", "path", "language", "text", "place")} if len(sides) > 1 else None
        yield _entry("comparison", item.id, sides[0], state="answered", status=item.status, question=item.question, reason=item.reason, relation=item.relation, against=against, aspects=list(dict.fromkeys(d.aspect for d in item.differences)), documents=[(s["source"], s["path"]) for s in sides], by=item.actor, at=store.written(item.ref)[1], judged=judged.AI if item.role == judged.ROLE else judged.PERSON)
    for item in decisions(store):
        if item.method in judged.SPOKEN and item.id not in known:
            yield _entry(DECIDED, item.id, _side(store, r.split_ref(item.occurrence)[0]), state="answered", status=item.verdict, question=item.question, reason=item.reason, documents=_read_from(store, item), by=item.actor, at=item.decided_at, judged=judged.who(item), **_now(store, today, r.split_ref(item.occurrence)[0]))


def _moment(store: Any, ident: str) -> int:
    """Number of the event in which somebody gave this answer. A later one can write it once more, for example with evidence that moved."""
    item = store.get(ident)
    said = lambda x: (x.actor, x.reason, x.decided_at) if x.kind == "decision" else (x.actor, x.reason, x.status)  # noqa: E731
    while item.rev > 1 and (before := store.find(f"{ident}@{item.rev - 1}")) and said(before) == said(item):
        item = before
    return store.order(item.ref)


def entries(store: Any, worker: Any, judge: bool = True) -> list[Entry]:
    """Everything that waits, first what is sure, see `upcoming.STAGES`, there what only rules found after the rest, the gravest findings first and the questions in the order of `next`, and then everything that somebody answered, the newest first."""
    today = store.today
    known = store.memory(f"findings {judge}", named=True)
    for ident in (every := store.ids("finding")):
        if ident not in known:
            known[ident] = store.traced(lambda: _sort(store, _finding(store, store.get(ident), today, judge), judge))
    found = [known[ident][1] for ident in every]
    found.sort(key=lambda x: (x["doubted"], r.SEVERITIES.index(x["severity"]) if x["severity"] else len(r.SEVERITIES), r.OWNERS.index(x["owner"]), x["place"], x["id"]))
    questions = [(ident, item) for ident, item in upcoming.queue(store, worker, judge)]
    waiting = {ident for ident, _ in questions} | {reviewing.decision_id(x.occurrence, x.question) for _, x in questions if x.kind == "recheck" and x.question}
    pairs = store.memory(f"pairs {judge}")
    for ident, x in questions:
        if x.kind == "comparison" and ident not in pairs:
            pairs[ident] = _apart(store, ident, x, judge)
    asked = [pairs[ident][1] if x.kind == "comparison" else _whole(_sort(store, _question(store, ident, x.row(store), today), judge)) for ident, x in questions]
    again = {r.split_ref(i)[0]: p.reason for status in ("open", "claimed") for p in store.heads("packet", status=status) if judged.asks(store, p, judge) for i in p.items if i.startswith("decision:")}
    opposite = {x["piece"] for x in judge_seen.opposites(store, short=True)} if judge else set()  # The same answers as `judge status` and `judge answers` count.
    against = lambda x: {**x, "marks": (*x["marks"], "disagree")} if x["id"] in opposite else x  # noqa: E731
    said = sorted(({**x, "again": again.get(x["id"], "")} for x in _answered(store, waiting, today)), key=lambda x: (_moment(store, x["id"]), x["at"], x["id"]), reverse=True)  # Times are whole seconds, and two people can answer in one of them.
    return [*sorted((*(_whole(against(x)) for x in found), *asked), key=lambda x: (STATES.index(x.state), upcoming.STAGES.index(x.stage))), *(_whole(against(_sort(store, x, judge))) for x in said)]


def _values(item: Mapping[str, Any]) -> dict[str, tuple[str, ...]]:
    """What an entry can be chosen by."""
    return {"kind": tuple(x for x in (item["kind"], item["relation"]) if x), "state": (item["state"],), "severity": (item["severity"],) if item["severity"] else (), "owner": (item["owner"],) if item["owner"] else (),
            "source": tuple(dict.fromkeys(x.partition("/")[0] for x in item["documents"])), "document": tuple(item["documents"]), "language": (item["language"],), "judged": item["marks"]}


def _marks(store: Any, ident: str, kind: str, last: str | None, doubted: bool, state: str, judge: bool, again: bool = False) -> tuple[str | None, tuple[str, ...]]:
    """Who said this last: `ai`, `person`, or `rules` as long as the judge or a person still has to look. Nothing if the judge is off and only a rule spoke. Then the values of the filter."""
    who, marks = last if last in (judged.AI, judged.PERSON) else judged.AI if kind == "comparison" and store.get(ident).role == judged.ROLE else None, []
    if who is None and judge and state == STATES[0] and (doubted or kind in ASKED):
        who = judged.RULES
    if who == judged.AI:
        said = store.get(ident)
        verdict = (said.extra or {}).get(judged.MARKED, {}).get("verdict", "contradicted") if kind == "finding" else said.reason.partition(": ")[0] if kind == "comparison" else said.verdict
        marks = [*(["waiting"] if again else []), *(["nothing"] if verdict == "insufficient" else [])]
    return who, ({judged.RULES: "waiting"}.get(who, who), *marks) if who else ()


def _sort(store: Any, item: dict[str, Any], judge: bool) -> dict[str, Any]:
    who, marks = _marks(store, item["id"], item["kind"], item["judged"], item["doubted"], item["state"], judge, bool(item.get("again")))
    return {**item, "who": who, "marks": marks}


def _words(item: Mapping[str, Any]) -> str:
    against = item["against"] or {}
    return fold(" ".join(str(x) for x in (item["id"], item["number"] or "", item["text"], item["said"], item["today"], item["shown"], item["place"], item["reason"], item["by"] or "", against.get("text", ""), against.get("place", ""), *item["documents"])))


def all_entries(store: Store, project: Project, moment: str) -> list[Entry]:
    """Kept as long as nothing was written and the rules are the same."""
    reader = quick(store)
    state = digest([ENGINE, reader.now, inputs(store, project, moment)])  # Not the newest event, because somebody can decide between the two questions. The next page looks again then.
    if reader.kept.get("state") != state:
        found = entries(reader, assessor(store, project, moment) if store.count("proposal") else None, project.judge)  # Only suggestions of a model have to be compared with the evidence of now.
        reader.keep(state=state, entries=found)
    return reader.kept["entries"]


def choose(store: Any, found: Iterable[Entry], chosen: Mapping[str, Iterable[str]], text: str = "", *, usual: bool = False) -> tuple[list[Entry], dict[str, dict[str, int]]]:
    """The entries that fit, and for every filter how many each of its values would leave if the others stay."""
    wanted, words = {k: frozenset(v) for k, v in chosen.items() if v}, fold(text).split()
    items: list[Entry] = []
    counted: dict[str, list[Entry]] = {name: [] for name in FACETS}  # those that only this filter leaves out
    for item in found:
        if words and not all(w in item.said(store) for w in words):
            continue
        values = item.values
        missed = [name for name, want in wanted.items() if want.isdisjoint(values[name])]
        if not missed:
            items.append(item)
        elif len(missed) == 1:
            counted[missed[0]].append(item)
    counts = {name: Counter(chain.from_iterable([x.values[name] for x in chain(items, counted[name], counted["state"] if usual and name == "judged" else ())])) for name in FACETS}  # `usual`: nobody chose a state. What somebody judged has left the usual one, and the filter for that still has to tell how much there is.
    return items, {name: dict(sorted(c.items(), key=lambda x: (-x[1], x[0]))) for name, c in counts.items()}


def _beside(items: list[Entry], ident: str) -> dict[str, Any]:
    """Where a piece stands in this selection, and which ones are before and after it."""
    at = next((n for n, x in enumerate(items) if x.id == ident), None)
    return {"id": ident, "at": at, "before": items[at - 1].id if at else None, "after": items[at + 1].id if at is not None and at + 1 < len(items) else None}


def search(config: Path, *, kinds: Iterable[str] = (), severities: Iterable[str] = (), states: Iterable[str] = (), owners: Iterable[str] = (), sources: Iterable[str] = (), documents: Iterable[str] = (), languages: Iterable[str] = (), judged_by: Iterable[str] = (),
           text: str = "", skip: int = 0, limit: int = SHOWN, around: str | None = None, state_dir: Path | None = None, clock: Clock = system_clock) -> Outcome:
    """`around` asks for the place of one ID in the selection, so that somebody can go on with the next one."""
    if not 0 <= limit <= MOST:
        raise InvalidInput(f"--limit expects a number from 0 to {MOST}")
    chosen = {"kind": tuple(kinds), "severity": tuple(severities), "state": tuple(states) or (STATES if judged_by else STATES[:1]), "judged": tuple(judged_by), "owner": tuple(owners), "source": tuple(sources), "document": tuple(documents), "language": tuple(languages)}
    project = load_project(config, state_dir=state_dir)
    with open_store(project, clock=clock) as store:
        basis = evaluated(store)
        moment = moment_of(project, None, clock)
        every = all_entries(store, project, moment)
        known = quick(store)
        items, counts = choose(known, every, chosen, text, usual=not states and not judged_by)
        shown = [x.make(known) for x in items[skip:skip + limit]]
        changed = upcoming.outdated(store, project, basis) if basis else [{"source": "", "subject": "evaluation", "reason": "missing", "detail": "nothing was evaluated yet, run kazproof audit"}]
        waiting = sum(x.state == STATES[0] for x in every)
        looked = standing(store) if basis and not waiting else None  # Only an empty list has to tell what was looked at. This reads everything.
    documents_ = counts["document"]
    counts["document"] = dict(sorted(list(documents_.items())[:LISTED]))
    result = {"earlier": sum(x.earlier for x in every), "judge": project.judge, "items": shown, "found": len(items), "waiting": waiting, "skip": skip, "limit": limit, "counts": counts, "documents": len(documents_), "around": _beside(items, around) if around else None, "evaluated": basis["moment"] if basis else None, "standing": looked}
    lines = [f"{len(items)} found, {waiting} waiting in total", *(y for x in shown for y in _told(x))]
    if left := len(items) - skip - len(shown):
        lines += ["", f"{left} more, go on with --skip {skip + len(shown)}"] if shown and left > 0 else []
    lines += [f"Incomplete: {x['detail']}" for x in changed]
    return Outcome("review search", result, lines, completeness="partial" if changed else "complete", diagnostics=changed, suppressed=max(0, left) if shown else 0)


def _told(item: Mapping[str, Any]) -> list[str]:
    short = lambda x: " ".join(x.split())[:160]  # noqa: E731
    grave, more = f"  {item['severity']}" if item["severity"] else "", f" and {count(item['places'] - 1, 'more place')}" if item["places"] > 1 else ""
    return ["", f"{item['id']}  {item['relation'] or item['kind']}{grave}  {item['status']}{('  judged by AI' + (', and the judge has to look again' if item.get('again') else '')) if item['judged'] == judged.AI else '  found by rules, not judged yet' if item['doubted'] else ''}", f"  {short(item['text'])}", f"  {item['place']}{more}", *([f"  {item['number']} of the earlier audit. {TOLD[item['became']]}"] if item["number"] else [f"  {TOLD[item['became']]}"] if item["became"] else []), *([f"  against {item['against']['place']}" + (f"  “{short(item['against']['text'])}”" if item["against"]["text"] else "")] if item["against"] else [])]
