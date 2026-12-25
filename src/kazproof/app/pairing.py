"""Keep one statement for each pair of pages that belong together: a written page and what a site shows, or a page and its translation."""
from __future__ import annotations

from collections import Counter
from collections.abc import Iterable, Iterator, Mapping
from dataclasses import dataclass, field, replace
from typing import Any

from ..domain import records as r
from ..domain.wire import digest, plain
from ..evidence import comparisons
from ..evidence.links import PAIRED, SITE_PAGE, TRANSLATED, proofs
from ..evidence.past import Past, past_of
from ..evidence.points import ORDER, Comparison, Examined, Pair, judge, points_of
from ..project import Project
from ..storage.store import Store
from .capture import current_view, latest_snapshot, source_record
from .outcome import count
from .waiting import each, go_on

OPERATION = "pair"
BATCH = 1000
VERSION = "page"


@dataclass
class Paired:
    pages: int = 0
    notes: list[dict[str, str]] = field(default_factory=list)


def _last(store: Store) -> r.Run | None:
    return store.latest(OPERATION)


def past(store: Store, source: str) -> Past:
    """What the files of a source said in every capture. The last pairing stored a summary, so that only newer ones are read."""
    last = _last(store)
    return past_of(store, source, plain(last.stats.get("past")) if last else None)


def open_comparison(store: Store, project: Project, spec: comparisons.Spec) -> Comparison | None:
    """Both sides as captured last, with all that they said before."""
    return comparisons.build(spec, lambda source: current_view(store, source), lambda source: source_record(project, next(s for s in project.sources if r.named_id("source", s.id) == source)).languages, lambda source: past(store, source))


def specs(project: Project) -> list[comparisons.Spec]:
    return [*project.sites, *project.translations]


def _selector(pair: Pair) -> str:
    return r.make_id("selector", pair.method, pair.group, pair.kind, pair.path, pair.place)


def _records(store: Store, pair: Pair) -> tuple[r.Claim, r.Occurrence, r.Selector, r.Binding]:
    base, name = dict(rev=1, project=store.project), (pair.method, pair.group, pair.kind, pair.path)
    claim = r.Claim(id=r.make_id("claim", *name), text=pair.text, language="en", extra={pair.method: pair.group, "about": pair.kind}, **base)
    occurrence = r.Occurrence(id=r.make_id("occurrence", *name), claim=f"{claim.id}@1", source=r.named_id("source", pair.source), path=pair.path, locator=r.Locator(path=pair.path),
                              language=pair.language, method=pair.method, status="resolved", **base)
    selector = r.Selector(id=_selector(pair), source=r.named_id("source", pair.other), form="counterpart", path=pair.place, key=f"{pair.method}:{pair.group}:{pair.kind}", context=(pair.path,), **base)
    return claim, occurrence, selector, r.Binding(id=r.make_id("binding", claim.id, selector.id, pair.question), claim=claim.id, selector=selector.id, question=pair.question, method=pair.method, **base)


def pairs_of(store: Store, spec: comparisons.Spec, found: Comparison) -> list[Pair]:
    """Every pair that both sides show now, and known ones that cannot be seen at the moment. Not being read is not being gone."""
    now, kept, method = list(found.pairs()), [], comparisons.method(spec)
    listed = {(p.kind, p.path) for p in now}
    for item in store.heads("occurrence", method=method):
        if item.state == "removed" or (extra := (claim := store.get(item.claim)).extra or {}).get(method) != spec.id:
            continue
        kind = extra["about"]
        if (kind, item.path) not in listed and found.unseen(kind, item.path):
            binding = next(b for b in store.referrers(claim.id, kind="binding") if b.role != "none")
            selector = store.get(binding.selector)
            kept.append(Pair(method, spec.id, kind, item.source.partition(":")[2], item.path, selector.source.partition(":")[2], selector.path, item.language, claim.text, binding.question))
    known = {place for p in kept for place in ((p.source, p.path), (p.other, p.place))}  # Its other side is not a page of its own now.
    return [*kept, *(p for p in now if (p.source, p.path) not in known)]


def examined(store: Store) -> set[tuple[str, str]]:
    """Files that the current comparisons of whole pages read, by source and path."""
    found = set()
    for evidence in proofs(store):
        if isinstance(evidence.observed, Mapping) and "points" in evidence.observed:
            selector = store.get(evidence.selector)
            if selector.key.startswith(f"{SITE_PAGE}:"):
                start = f"file:{selector.source} "
                found |= {(start[5:-1], k.removeprefix(start)) for k in evidence.dependencies if k.startswith(start)}
    # A translation rests on its original. The original itself needs its own review.
    return found | {(o.source, o.path) for o in store.heads("occurrence", method=TRANSLATED) if o.state != "removed" and (store.get(o.claim).extra or {}).get("about") == VERSION}


def captured(store: Store, project: Project) -> dict[str, str]:
    """All captures of the sources whose history counts. An old text can come from any of them."""
    return {name: digest(store.captures(r.named_id("source", name))) for name in dict.fromkeys(x for s in specs(project) for x in comparisons.historic(s))}


def refresh(store: Store, project: Project, *, actor: str) -> Paired:
    """Without a change of the pages or the project nothing is written."""
    result, wanted_specs, last = Paired(), specs(project), _last(store)
    if not wanted_specs and (last is None or not last.stats.get("pages")):
        return result
    names = dict.fromkeys(x for s in wanted_specs for x in comparisons.sources(s))
    basis = {"version": comparisons.VERSION, "snapshots": {n: v.id if (v := latest_snapshot(store, r.named_id("source", n))) else None for n in names},
             "captured": captured(store, project), "pairs": digest([[comparisons.method(s), plain(s)] for s in wanted_specs]),
             "languages": {n: list(source_record(project, s).languages) for s in project.sources if (n := s.id) in names}, "withheld": store.mark}
    if last is not None and all(plain(last.stats.get(k)) == v for k, v in basis.items()):
        return Paired(last.stats["pages"], [dict(x) for x in last.stats["notes"]])
    run = store.start_run(OPERATION, digest(basis), owner=actor)
    wanted: list[Pair] = []
    kept: set[tuple[str, str]] = set()  # what was not captured completely keeps what is known
    for spec in wanted_specs:
        go_on()
        found = open_comparison(store, project, spec)
        if found is None:
            kept.add((comparisons.method(spec), spec.id))
            result.notes.append(_uncaptured(spec))
            continue
        wanted += pairs_of(store, spec, found)
        result.notes += found.notes()
    known = {o.id: o for o in store.heads("occurrence", method=PAIRED)}
    seen: set[str] = set()
    for start in range(0, len(wanted), BATCH):
        with store.change(OPERATION, actor=actor, reason=f"Pages of {', '.join(s.id for s in wanted_specs)}") as change:
            for pair in each(wanted[start:start + BATCH], "Looking for the pages that belong together", start, len(wanted)):
                claim, occurrence, selector, binding = _records(store, pair)
                saved = change.save(claim)
                change.save(replace(occurrence, claim=saved.ref))
                if store.find(selector.id) is None:
                    change.save(selector)
                change.save(binding)
                for other in store.referrers(claim.id, kind="binding"):
                    if other.id != binding.id and other.method in PAIRED and other.role != "none":
                        change.save(replace(other, role="none"))
                seen.add(occurrence.id)
    gone = [o for i, o in known.items() if i not in seen and o.state != "removed" and (o.method, (store.get(o.claim).extra or {}).get(o.method)) not in kept]
    if gone:
        with store.change(OPERATION, actor=actor, reason="Pages that are no longer compared") as change:
            for item in gone:
                change.save(replace(item, state="removed"))
                for binding in store.referrers(r.split_ref(item.claim)[0], kind="binding"):
                    change.save(replace(binding, role="none"))
    result.pages = len(wanted)
    summaries = {n: store.blobs.put(past(store, n).encode()) for n in (r.named_id("source", x) for x in captured(store, project))}
    run.finish("completed", {**basis, "pages": result.pages, "notes": result.notes, "past": summaries})
    return result


def _uncaptured(spec: comparisons.Spec) -> dict[str, str]:
    return {"source": comparisons.sources(spec)[1], "subject": f"{comparisons.method(spec)} {spec.id}", "reason": "no_snapshot", "detail": "its pages were not captured, run kazproof snapshot"}


# Report -----------------------------------------------------------------------------------------------------

@dataclass
class Table:
    """The rows of one command with the text for people."""

    rows: list[dict[str, Any]] = field(default_factory=list)
    notes: list[dict[str, str]] = field(default_factory=list)
    reasons: dict[str, str] = field(default_factory=dict)  # of deliberate differences

    def add(self, store: Store, project: Project, spec: comparisons.Spec, agrees: str, keep: Any = None) -> None:
        """Compare now. `keep` says which pairs the caller wants."""
        found = open_comparison(store, project, spec)
        if found is None:
            self.notes.append(_uncaptured(spec))
            return
        self.notes += found.notes()
        self.reasons |= comparisons.reasons(spec)
        rows = [_row(pair, _checked(store, found, pair), agrees) for pair in pairs_of(store, spec, found) if keep is None or keep(pair)]
        self.rows += rows
        if keep is None:
            self.notes += found.unused({o["omission"] for row in rows for o in row["omitted"]})


def _checked(store: Store, comparison: Comparison, pair: Pair) -> Examined:
    """A comparison now, with what the last evaluation knew of files that cannot be read any more."""
    found = comparison.check(pair.kind, pair.path)
    before = store.find(r.make_id("evidence", _selector(pair)))
    if before is not None and isinstance(before.observed, Mapping):
        found.recall(points_of(before.observed))
    return found


def _row(pair: Pair, found: Examined, agrees: str) -> dict[str, Any]:
    status = {"agrees": agrees, "disagrees": "different", "unknown": "not proven"}[judge(found.wire()).state]
    return {pair.method: pair.group, "about": pair.kind, "page": f"{pair.source}/{pair.path}", "address": pair.place, "language": pair.language, "status": status, **found.wire()}


def grouped(rows: Iterable[dict[str, Any]]) -> list[tuple[dict[str, Any], list[str], str]]:
    """Equal defects of several pages stand together, the gravest first. Each comes with the pages and the place on the other side where it is seen first."""
    groups: dict[tuple[str, ...], tuple[dict[str, Any], list[str], str]] = {}
    for row in rows:
        group = next(row[m] for m in PAIRED if m in row)
        for point in row["points"]:
            name = (group, point["cause"]) if point.get("cause") else (group, row["page"], point["kind"], point.get("view", ""), point.get("text", ""), point.get("shown", ""))
            entry = groups.setdefault(name, (point, [], row["address"]))
            if row["page"] not in entry[1]:
                entry[1].append(row["page"])
            if ORDER.index(point["severity"]) < ORDER.index(entry[0]["severity"]):
                groups[name] = (point, entry[1], row["address"])
    return sorted(groups.values(), key=lambda g: (g[0].get("open", False), ORDER.index(g[0]["severity"]), -len(g[1]), g[1][0]))


def left_out(rows: Iterable[Mapping[str, Any]], reasons: Mapping[str, str]) -> Iterator[str]:
    for name, number in sorted(Counter(o["omission"] for row in rows for o in row["omitted"]).items()):
        yield f"left out on purpose: {count(number, 'passage')}, {name}. {reasons[name]}"
