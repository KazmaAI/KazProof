"""Whether an earlier audit fits the sources that were chosen for it, and which ones would fit better. It only looks at the newest captures and writes nothing."""
from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from functools import cached_property
from typing import Any

from ..domain import records as r
from ..domain.errors import IntegrityError, InvalidInput, NotFound
from ..evidence.view import View
from ..project import Project
from ..sources import audit as a
from ..storage.store import Store
from . import present

FOUND, CHANGED, ABSENT, UNREAD, UNMAPPED = "found", "changed", "absent", "unread", "unmapped"
DOCUMENTS, EVIDENCE = "documents", "evidence"
STEPS, TRIED, SAME, SHOWN = 12, 40, 200, 3  # rounds of the search, beginnings that are looked at in each, files with one name, examples
FOLDERS = 20  # beginnings of paths that are told

Target = tuple[str, str]  # a source, and the folder in it


@dataclass(frozen=True)
class Said:
    """A sentence of the earlier audit, or a place that it named as evidence and of which it told only the lines."""

    path: str
    text: str = ""
    language: str = ""
    lines: tuple[int, ...] = ()


@dataclass
class Fit:
    """Looks up what the audit names in the captures of the project."""

    store: Store
    project: Project
    audit: a.Audit
    _known: dict[tuple[Said, str, str], str] = field(default_factory=dict)

    @cached_property
    def today(self) -> present.Today:
        return present.newest(self.store)

    @cached_property
    def views(self) -> dict[str, View]:
        return {s.id: view for s in self.project.sources if self.store.find(r.named_id("source", s.id)) is not None and (view := self.today.view(r.named_id("source", s.id))) is not None}

    @cached_property
    def named(self) -> dict[str, list[Said]]:
        """What the audit says last about each of its statements, and what it cites, by the name that tells where it lies."""
        latest = {row.data["id"]: row.data for item in self.audit.passes for row in item.claims}
        found: dict[str, list[Said]] = {DOCUMENTS: [Said(x["doc"], x["claim"], x["lang"]) for x in latest.values()], EVIDENCE: []}
        cited: dict[tuple[str, Said], None] = {}
        for x in latest.values():
            for token in x.get("evidence", ()):
                space, path, *lines = a.citation(token)
                cited[space or EVIDENCE, Said(path, lines=tuple(lines))] = None
            for path in x.get("evidence_files", ()):
                space, relative = a.namespace(path)
                cited[space or EVIDENCE, Said(relative)] = None
        for space, item in cited:
            found.setdefault(space, []).append(item)
        return found

    # One sentence ----------------------------------------------------------------------------------------------------

    def state(self, item: Said, source: str, path: str) -> str:
        """What became of it if it is looked for at this place."""
        key = item, source, path
        if key not in self._known:
            self._known[key] = self._state(item, source, path)
        return self._known[key]

    def _state(self, item: Said, source: str, path: str) -> str:
        if (view := self.views.get(source)) is None:
            return UNREAD
        if view.entry(path) is None:
            return UNREAD if view.unread(path) else ABSENT
        try:
            if item.text:
                return FOUND if self.today.holds(view, path, item.text, item.language) is not None else CHANGED
            return FOUND if not item.lines or view.transcript(path) is not None or item.lines[-1] <= view.text(path).line_count else CHANGED
        except (InvalidInput, NotFound, IntegrityError):
            return UNREAD

    def counts(self, items: Iterable[Said], place: Callable[[str], Target | None]) -> Counter[str]:
        return Counter(self.state(x, *to) if (to := place(x.path)) else UNMAPPED for x in items)

    # The best places -------------------------------------------------------------------------------------------------

    @cached_property
    def files(self) -> dict[str, dict[str, list[str]]]:
        """The files of each source by their last name."""
        found: dict[str, dict[str, list[str]]] = {}
        for source, view in self.views.items():
            names = found[source] = defaultdict(list)
            for path in view.entries:
                names[path.rpartition("/")[2]].append(path)
        return found

    def _candidates(self, items: Iterable[Said]) -> dict[tuple[str, str, str], set[str]]:
        """What could stand for the beginning of the paths: the beginning in the audit, the source and the folder in it, with the paths that it finds."""
        found: dict[tuple[str, str, str], set[str]] = defaultdict(set)
        for path in dict.fromkeys(x.path for x in items if "://" not in x.path):
            parts = path.split("/")
            for source, names in self.files.items():
                here = names.get(parts[-1], ())
                for entry in here if len(here) <= SAME else [x for x in here if x.endswith(path) or path.endswith(x)]:
                    theirs, same = entry.split("/"), 1
                    while same < min(len(parts), len(theirs)) and parts[-same - 1] == theirs[-same - 1]:
                        same += 1
                    found["".join(f"{x}/" for x in parts[:-same]), source, "".join(f"{x}/" for x in theirs[:-same])].add(path)
        return found

    def _worth(self, items: Sequence[Said], begin: str, to: Target) -> tuple[int, int]:
        """How many sentences are found this way, and how many of their files are there."""
        found = Counter(self.state(x, to[0], to[1] + x.path.removeprefix(begin)) for x in items if x.path.startswith(begin))
        return found[FOUND], found[FOUND] + found[CHANGED]

    def best(self, items: Sequence[Said], *, whole: bool = False) -> dict[str, Target]:
        """For each beginning of the paths the one source that fits clearly better than every other. Nothing is told about paths for which two sources fit alike.
        `whole` allows only one source for everything, because a citation prefix cannot be divided."""
        left, result, texts = list(items), {}, any(x.text for x in items)
        for _ in range(STEPS):
            options = {k: paths for k, paths in self._candidates(left).items() if k[0] not in result and not (whole and k[0])}
            if not options:
                break
            tried = sorted(options, key=lambda k: (-len(options[k]), k))[:TRIED]
            values = {k: self._worth(left, k[0], k[1:]) for k in tried}
            first = max(tried, key=lambda k: (*values[k], -len(k[0]), -len(k[2])))
            begin, *to = first
            here = [x for x in left if x.path in options[first]]
            rivals = [self._worth([x for x in here if x.path.startswith(k[0])], k[0], k[1:]) for k in tried if k[1] != first[1]]  # Two folders of one source are told apart by what they hold, and then the shorter one counts.
            mine = self._worth(here, begin, (to[0], to[1]))
            measure = 0 if texts and mine[0] else 1  # A page that is there says something only as long as no sentence does.
            other = max((x[measure] for x in rivals), default=0)
            if mine[measure] and other * 2 <= mine[measure] and (measure == 0 or not texts or not result):
                result[begin] = to[0], to[1]
                left = [x for x in left if x.path not in options[first] and not (begin and x.path.startswith(begin))]
            else:
                left = [x for x in left if x.path not in options[first]]
        return result


def _place(maps: Mapping[str, Target], space: str) -> Callable[[str], Target | None]:
    """Where a path of the audit lies with this mapping, as `Converter.at` says it."""
    folders = sorted((k for k in maps if k.endswith("/")), key=len, reverse=True) if space in (DOCUMENTS, EVIDENCE) else []

    def find(path: str) -> Target | None:
        key = next((x for x in folders if path.startswith(x)), space)
        return (maps[key][0], maps[key][1] + path.removeprefix(key if key != space else "")) if key in maps else None
    return find


def _told(maps: Mapping[str, Target]) -> dict[str, str]:
    return {k: f"{source}/{folder}" if folder else source for k, (source, folder) in sorted(maps.items())}


def _numbers(found: Counter[str]) -> dict[str, int]:
    return {k: found[k] for k in (FOUND, CHANGED, ABSENT, UNREAD, UNMAPPED)}


def _proposed(fit: Fit, maps: Mapping[str, Target]) -> dict[str, Target]:
    """The chosen mapping with whatever finds more sentences."""
    better = dict(maps)
    for space in (DOCUMENTS, *(k for k in fit.named if k != DOCUMENTS)):
        items = fit.named[space]
        now = fit.counts(items, _place(better, space))
        if not items or now[FOUND] == len(items):
            continue
        offered = {begin or space: to for begin, to in fit.best(items, whole=space not in (DOCUMENTS, EVIDENCE)).items()}
        trial = {**better, **offered}
        if fit.counts(items, _place(trial, space))[FOUND] > now[FOUND]:
            better = trial
    for space in (DOCUMENTS, EVIDENCE):  # A choice that no path needs any more is no part of the proposal.
        if space in better and fit.named[space] and all(any(k.endswith("/") and x.path.startswith(k) for k in better) for x in fit.named[space]):
            better.pop(space)
    return better


def look(store: Store, project: Project, audit: a.Audit, maps: Mapping[str, Target]) -> dict[str, Any]:
    """`maps` is the chosen mapping. `statements` and `evidence` count what is found with it, and `proposal` is a mapping that finds more, or null."""
    fit = Fit(store, project, audit)
    if not fit.views:
        return {"captured": False, "statements": len(fit.named[DOCUMENTS]), "warning": "never_read", "proposal": None}
    items, cited = fit.named[DOCUMENTS], [(space, x) for space in fit.named if space != DOCUMENTS for x in fit.named[space]]
    said = fit.counts(items, _place(maps, DOCUMENTS))
    proof = sum((fit.counts([x], _place(maps, space)) for space, x in cited), Counter())
    better = _proposed(fit, maps)
    offer = None
    if better != dict(maps):
        there, proven = fit.counts(items, _place(better, DOCUMENTS)), sum((fit.counts([x], _place(better, space)) for space, x in cited), Counter())
        if there[FOUND] >= said[FOUND] and (there[FOUND], proven[FOUND]) > (said[FOUND], proof[FOUND]):  # Whoever took these sources is not asked for the same ones again.
            offer = {"maps": _told({k: v for k, v in better.items() if maps.get(k) != v}), "all": _told(better), "found": _numbers(there), "evidence": _numbers(proven)}
    lost = {k: [x for x in items if (fit.state(x, *to) if (to := _place(maps, DOCUMENTS)(x.path)) else UNMAPPED) == k] for k in (ABSENT, UNMAPPED, CHANGED) if said[k]}
    most = max((UNMAPPED, ABSENT, UNREAD, CHANGED), key=lambda k: said[k])
    return {"captured": True, "statements": len(items), "found": _numbers(said), "evidence": _numbers(proof), "warning": most if items and said[FOUND] * 2 < len(items) else None, "proposal": offer,
            "folders": _folders(items, fit, maps), "examples": {k: [{"path": x.path, "text": x.text[:200]} for x in v[:SHOWN]] for k, v in lost.items()}}


def _folders(items: Iterable[Said], fit: Fit, maps: Mapping[str, Target]) -> list[dict[str, Any]]:
    """The first folders of the audit, so that a person can say for each where it lies."""
    parts: dict[str, list[Said]] = defaultdict(list)
    for x in items:
        first, sep, _ = x.path.partition("/")
        if sep and "://" not in x.path:
            parts[f"{first}/"].append(x)
    place = _place(maps, DOCUMENTS)
    return [{"folder": k, "statements": len(v), "found": fit.counts(v, place)[FOUND]} for k, v in sorted(parts.items())][:FOLDERS]


def lines(found: Mapping[str, Any]) -> Iterator[str]:
    """The same for a console."""
    if not found["captured"]:
        yield "No source was read yet, so nobody can tell whether the sentences of this audit stand in your documents. Read them first with kazproof snapshot"
        return
    said, proof, total = found["found"], found["evidence"], found["statements"]
    yield f"Of {total} old sentences, the words of {said[FOUND]} are in the chosen sources"
    yield from (f"  {n} {told}" for k, told in WHY.items() if (n := said[k]))
    if places := sum(proof.values()):
        yield f"Of {places} places of evidence, {proof[FOUND]} are there"
    if found["warning"] == CHANGED and not found["proposal"]:  # Nothing can be chosen better.
        yield "Most of the old sentences are not on their pages now, although the pages are there. They were corrected since, or this is another version of the documents"
    elif found["warning"]:
        yield f"Warning: most of the old sentences were not found. {ADVICE[found['warning']]}"
    if offer := found["proposal"]:
        yield f"These sources fit better, {offer['found'][FOUND]} sentences and {offer['evidence'][FOUND]} places of evidence are found with them:"
        yield f"  {' '.join(f'--map {k}={v}' for k, v in offer['all'].items())}"


WHY = {CHANGED: "are not on their page now, although the page is there", ABSENT: "are on pages that the chosen source does not have", UNREAD: "are on pages that could not be read", UNMAPPED: "have no source, because nobody said which one holds them"}
ADVICE = {UNMAPPED: "Say with --map which source holds the documents", ABSENT: "The chosen source does not have these pages, so it is probably another one", UNREAD: "Their pages could not be read", CHANGED: "The pages are there. Either they were corrected since, or this is another version of them"}
