"""What waits for the judge, the gravest first, and packages of it by page and cause. Looking changes nothing."""
from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Collection, Iterable, Mapping
from dataclasses import dataclass, field
import re
from typing import Any

from ..assist import prose
from ..domain import records as r
from ..domain.errors import InvalidInput
from ..domain.wire import digest, plain
from ..evidence import judged
from ..evidence.assess import Assessor
from ..evidence.links import PAIRED, decisions, unclassified
from ..evidence.points import Point, key, points_of
from ..evidence.view import View
from ..project import Project
from ..storage.store import Store
from . import comparing, judge_texts, nearby, suggesting
from .auditing import evaluated, exemption, waiting
from .findings import WRONG

KINDS = ("contradiction", "pair", "open", "unlinked", "agreement", "across")  # the order in which the judge gets them
SHOWN, MOST = 15, 50
ACROSS = "across"  # the ID of the question which undecided statements contradict each other, and in `extra` of a decision that this was asked
OPEN, WORDS = ("insufficient", "no_claim"), 4  # verdicts that nothing decided. Advice can contradict advice, but a heading cannot, so it needs this many words
AROUND = 3  # lines before and after a sentence
PASSAGES, CLOSEST, ALONE = 8, 3, 5  # of one item, the closest places beside those that rules chose, and if they chose none
LONGEST = 1500  # characters of one passage
TOLD = {"contradiction": "said to be wrong by rules", "pair": "two texts that differ", "open": "not decided", "unlinked": "without evidence", "agreement": "said to be right by rules", "across": "about all undecided sentences together"}
SAYS = {**dict.fromkeys(("conflict", "outdated"), "contradiction"), **dict.fromkeys(comparing.AGREES, "agreement")}  # what rules think of two statements
PAIRS = {"disagreement": "pair", "missing": "missing", "extra": "missing", "order": "missing", "basis": "figure", "stale": "figure"}  # the question about a comparison without a document that governs


@dataclass
class Wait:
    """One question for the judge. `id` is that of the statement, the comparison or the finding between two languages."""

    id: str
    kind: str
    asks: str  # a key of judge_texts.QUESTIONS
    occurrence: str
    decisions: list[r.Decision] = field(default_factory=list)
    comparisons: list[r.Comparison] = field(default_factory=list)
    finding: r.Finding | None = None
    cause: str = ""  # equal for places that rules found wrong for the same reason
    again: str = ""  # why a verdict of the judge does not count any more
    grade: int = 2  # number of the severity

    def order(self, place: r.Occurrence) -> tuple[Any, ...]:
        """The gravest first, and on one page in the order of reading."""
        return KINDS.index(self.kind), self.grade, page_of(place), place.locator.start_byte or 0, self.id


def _cause(item: r.Comparison) -> str:
    return digest([item.governing, item.relation, [(d.aspect, d.governing, d.other) for d in item.differences]])[:16]


def _grade(store: Store, decision: str) -> int:
    found = store.find(r.make_id("finding", decision))
    return r.SEVERITIES.index(found.severity) if found is not None else 2


def compared(store: Store, place: r.Occurrence) -> tuple[tuple[str, str], tuple[str, str]] | None:
    """The two pages of a statement about whole pages."""
    for binding in store.referrers(r.split_ref(place.claim)[0], kind="binding"):
        selector = store.get(binding.selector)
        if selector.form == "counterpart":
            return page_of(place), (selector.source.partition(":")[2], selector.path)
    return None


def joined(pairs: Iterable[tuple[tuple[str, str], tuple[str, str]]]) -> dict[tuple[str, str], set[tuple[str, str]]]:
    """Each page with all of its versions."""
    groups: dict[tuple[str, str], set[tuple[str, str]]] = {}
    for one, other in pairs:
        whole = groups.get(one, {one}) | groups.get(other, {other})
        groups.update(dict.fromkeys(whole, whole))
    return groups


def pages_with_versions(store: Store) -> dict[tuple[str, str], set[tuple[str, str]]]:
    return joined(x for method in PAIRED for o in store.heads("occurrence", method=method) if o.state != "removed" and (x := compared(store, o)) is not None)


def _settled(store: Store, current: Iterable[r.Decision]) -> set[str]:
    """Statements about which a person has spoken: with a decision, or by confirming what a rule had found. After a correction, the judge looks at the new words."""
    return {r.split_ref(d.occurrence)[0] for d in current if d.basis == "reviewed" or d.basis != judged.BASIS and d.verdict in WRONG and (found := store.find(r.make_id("finding", d.id))) is not None and found.status not in ("open", "awaiting_verification", "closed", "withdrawn", "uncompared")}


def undecided(store: Store) -> tuple[dict[str, r.Occurrence], set[str]]:
    """Statements that nothing decides, also advice and those that contradict each other, and those of them that nobody has compared with the others yet. Both are empty if they all stand on one page."""
    found, fresh, busy, current = {}, set(), {i.partition("@")[0] for x in waiting(store).values() for p in x for i in p.items}, decisions(store)
    settled = _settled(store, current)
    for d in current:
        done = (d.extra or {}).get(ACROSS)
        if d.basis != judged.BASIS or d.verdict not in OPEN and not (d.verdict == "conflict" and done) or d.id in busy:
            continue
        place = store.get(r.split_ref(d.occurrence)[0])
        if place.id in settled or d.verdict == "no_claim" and len(re.findall(r"\w+", store.get(place.claim).text)) < WORDS:
            continue
        if place.state == "removed" or place.status != "resolved" or place.method in PAIRED:
            continue
        found[place.id] = place
        if not done:
            fresh.add(place.id)
    if fresh:
        groups = pages_with_versions(store)
        if len({min(groups.get(page_of(o), {page_of(o)})) for o in found.values()}) < 2:
            return {}, set()
    return found, fresh


def queue(store: Store, *, judged_too: bool = False) -> list[Wait]:
    """Everything that nobody but a rule or an earlier audit has looked at. What a person decided is never handed out. `judged_too` adds what the judge answered already, so that it can correct itself."""
    result: dict[str, Wait] = {}
    places = {o.id: o for o in store.heads("occurrence") if o.state != "removed"}
    known: dict[str, set[str]] = defaultdict(set)  # statements with an answer, by who gave it
    packets = {i.partition("@")[0]: p.reason for found in waiting(store).values() for p in found for i in p.items if i.startswith("decision:")}
    current = decisions(store)
    settled = _settled(store, current)
    for d in current:
        ident = r.split_ref(d.occurrence)[0]
        place = places.get(ident)
        if place is None:
            continue
        known[ident].add(judged.who(d))
        if ident in settled or place.status != "resolved" and place.method not in PAIRED:
            continue
        again = packets.get(d.id, "") if d.basis == judged.BASIS else ""
        if d.basis == judged.BASIS and not again and not judged_too or d.verdict == "out_of_scope":
            continue
        if place.method in PAIRED:
            if d.verdict in ("insufficient", "partial") or again or d.basis == judged.BASIS and "differences" not in (d.extra or {}):
                result[ident] = Wait(ident, "open", "page", ident, [d], again=again)
            continue
        kind = "open" if again or d.method == "unjudged" else "contradiction" if d.verdict in WRONG else "agreement" if d.verdict in ("supported", "partial") else "open"
        one = result.setdefault(ident, Wait(ident, kind, "statement", ident, grade=_grade(store, d.id)))
        one.decisions.append(d)
        one.again = one.again or again
        if KINDS.index(kind) < KINDS.index(one.kind):
            one.kind = kind
        one.cause = one.cause or (digest([sorted(e.partition("@")[0] for e in d.evidence), d.verdict])[:16] if kind == "contradiction" and d.evidence else "")
    for c in store.heads("comparison"):
        if c.status != "open" and c.role != judged.ROLE or c.status == "closed" or c.role == judged.ROLE and not judged_too:
            continue  # A person answered it, or the judge confirmed it already and it waits for a correction.
        sides = [i for i in (c.other, c.governing) if i]
        if any(i not in places or i in settled for i in sides):
            continue
        if c.rule and c.governing and c.other and c.relation in comparing.PAIRED:
            kind = SAYS.get(c.relation, "open")
            if places[c.other].method in PAIRED:
                result.setdefault(c.other, Wait(c.other, "open", "page", c.other)).comparisons.append(c)  # No rule can say anything about two whole pages.
                continue
            one = result.setdefault(c.other, Wait(c.other, kind, "statement", c.other))
            one.comparisons.append(c)
            if KINDS.index(kind) < KINDS.index(one.kind):
                one.kind = kind
            if kind == "contradiction":
                one.cause = _cause(c)
        elif c.relation in comparing.WORK:
            result[c.id] = Wait(c.id, "pair" if c.relation == "disagreement" else "open", PAIRS.get(c.relation, "pair"), sides[0], comparisons=[c], cause=_cause(c) if c.relation == "disagreement" else "")
    needless = exemption(store, (evaluated(store) or {}).get("moment"))
    open_ = {place for _, place in unclassified(store, known)}
    beside = comparing.beside(store)
    for ident, place in places.items():
        if ident in result or ident in known or place.method in PAIRED or place.status != "resolved":
            continue
        if ident in open_:
            result[ident] = Wait(ident, "open", "unclassified", ident)
        elif not needless(place) and ident not in beside:
            result[ident] = Wait(ident, "unlinked", "unlinked", ident, grade=_weight(store.get(place.claim)))
    for f in store.heads("finding", status=("open", "withdrawn") if judged_too else "open"):
        members, mark = (f.extra or {}).get("members"), judged.MARKED in (f.extra or {})
        if f.origin is not None or not members or mark and not judged_too or not mark and f.status != "open":
            continue
        if judged.by_person(f, map(store.get, f.decisions)):
            continue  # A person spoke of this difference, whatever else the pages say differently.
        place = r.split_ref(store.get(f.extra.get("shows") or next(iter(members))).occurrence)[0]
        if place in places and place not in settled:
            result[f.id] = Wait(f.id, "pair", "languages", place, finding=f, grade=r.SEVERITIES.index(f.severity))
    if not judged_too:  # Whether two pages say the same follows from the answers about their sentences, so nobody is asked before those are there.
        busy = {page_of(places[w.occurrence]) for w in result.values() if w.asks != "page"}
        for w in [w for w in result.values() if w.asks == "page"]:
            if busy & {*(compared(store, places[w.occurrence]) or ())}:
                del result[w.id]
        if not result and (fresh := undecided(store)[1]):  # The last question of all, because a page alone cannot show that another one says something else.
            return [Wait(ACROSS, "across", "across", min(fresh))]
    return sorted(result.values(), key=lambda w: w.order(places[w.occurrence]))


def _weight(claim: r.Claim) -> int:
    """A sentence that states a number or a duty is more often wrong, and it matters more."""
    return 1 if claim.predicate is not None or claim.modality in ("must", "must_not") else 2 if claim.polarity == "negative" or any(c.isdigit() for c in claim.text) else 3


def page_of(item: r.Occurrence) -> tuple[str, str]:
    return item.source.partition(":")[2], item.locator.path or item.path


def counted(found: Iterable[Wait]) -> dict[str, int]:
    kinds = Counter(w.kind for w in found)
    return {"total": sum(kinds.values()), **{k: kinds[k] for k in KINDS}}


def counts_line(left: Mapping[str, int]) -> str:
    return ", ".join(f"{left[k]} {TOLD[k]}" for k in KINDS if left[k])


def told(store: Store, project: Project) -> dict[str, Any]:
    """For everybody who asks how a check stands: whether the judge is on, and what waits for it."""
    return {"on": project.judge, "waiting": counted(queue(store) if project.judge else ())}


def next_lines(state: Mapping[str, Any]) -> list[str]:
    """What comes after a check."""
    left = state["waiting"]["total"]
    if not state["on"] or not left:
        return []
    return [f"The judge is next: {left} {'question waits' if left == 1 else 'questions wait'} for an AI agent. Until then the results are only what rules found",
            "  Paste the text of kazproof agent prompt work into your agent, or let a permitted model answer with kazproof judge run"]


def package(store: Store, found: list[Wait], kind: str | None, limit: int) -> tuple[list[Wait], int]:
    """The page with the gravest piece, and the other places of the same cause. Second is how many more wait on that page."""
    chosen = [w for w in found if kind in (None, w.kind) and w.id != ACROSS]
    if not chosen:
        return [], 0
    page = page_of(store.get(chosen[0].occurrence))
    here = [w for w in chosen if page_of(store.get(w.occurrence)) == page]
    taken = here[:limit]
    causes = {w.cause for w in taken if w.cause}
    twins = [w for w in chosen if w.cause in causes and w not in here]
    return [*taken, *twins[:limit - len(taken)]], len(here) - len(taken)


# One item ---------------------------------------------------------------------------------------------------------

def around(view: View | None, path: str, line: int | None, last: int | None = None) -> str:
    """The sentence with the lines beside it, as they stand in the file."""
    if view is None or line is None:
        return ""
    try:
        text = view.text(path)
        return text.lines(max(1, min(line, text.line_count) - AROUND), min(text.line_count, (last or line) + AROUND))
    except InvalidInput:
        return ""


def _spoken(text: str) -> dict[str, Any]:
    told = prose.addressed(text)
    return {"speaks_to_a_model": told} if told else {}


class Maker:
    """Builds the items of a package. Files and the index are read once."""

    def __init__(self, store: Store, project: Project, worker: Assessor):
        self.store, self.project, self.worker = store, project, worker
        self.near = nearby.Nearby(store, project)
        self.roles = {s.id: s.role for s in project.sources}

    def view(self, source: str) -> View | None:
        return self.near.view(source) if source in self.roles else None

    def side(self, ident: str) -> dict[str, Any]:
        item = self.store.get(ident)
        claim, (source, path) = self.store.get(item.claim), page_of(item)
        beside = around(self.view(source), path, item.locator.start_line, item.locator.end_line)
        scope = {k: v for k, v in {**plain(claim.scope.dims), "effective_from": claim.scope.effective_from, "effective_to": claim.scope.effective_to}.items() if v}
        return {"text": claim.text, "file": f"{source}/{path}", "line": item.locator.line, "at": item.locator.inside, "language": item.language, "around": beside, "under": list(claim.context), "holds_for": scope, "occurrence": ident, **_spoken(f"{claim.text}\n{beside}")}

    def _spot(self, source: str, path: str, line: int | None) -> tuple[int | None, str]:
        """The line in the file, or how the place is called in a file without lines."""
        view = self.view(source)
        try:
            if view is None or line is None or view.transcript(path) is None:
                return line, ""
            text = view.text(path)
            return None, view.locate(path, text.starts[line - 1], text.ends[line - 1]).inside
        except (InvalidInput, KeyError, IndexError):
            return None, ""

    def _between(self, wait: Wait) -> tuple[dict[str, Any], dict[str, Any], list[str]]:
        """Both passages of a difference between two languages, or between a page and its site."""
        found = wait.finding
        decision = self.store.get(found.extra.get("shows") or next(iter(found.extra["members"])))
        page = self.store.get(r.split_ref(decision.occurrence)[0])
        for one, point in self.points(decision, found.extra["members"][decision.id]):
            selector = self.store.get(one.selector)
            source, path = page_of(page)
            other, there = selector.source.partition(":")[2], selector.path
            here, theres = self._spot(source, path, point.shown_line), self._spot(other, there, point.line)
            written = "" if point.text == point.shown and point.line is None else point.text  # It has no original at all.
            mine = {"text": point.shown, "file": f"{source}/{path}", "line": here[0], "at": here[1], "language": page.language, "around": around(self.view(source), path, point.shown_line), "under": list(point.heading), "holds_for": {}, "occurrence": page.id}
            theirs = {"text": written, "file": f"{other}/{there}", "line": theres[0], "at": theres[1], "language": self._language(other, there), "around": around(self.view(other), there, point.line), "under": list(point.heading), "holds_for": {}, "occurrence": None}
            return mine | _spoken(f"{point.shown}\n{mine['around']}"), theirs | _spoken(f"{point.text}\n{theirs['around']}"), [point.told]
        return self.side(page.id), {}, [found.actual]

    def _language(self, source: str, path: str) -> str:
        view = self.view(source)
        return (view.entries[path].language if view and path in view.entries else None) or self.project.languages[0]

    def points(self, decision: r.Decision, keys: Collection[str]) -> list[tuple[r.Evidence, Point]]:
        found = []
        for ref in decision.evidence:
            one = self.store.get(ref)
            if isinstance(one.observed, Mapping) and "points" in one.observed:
                found += [(one, p) for p in points_of(one.observed) if key(p)[:16] in keys]
        return found

    def _passage(self, source: str, path: str, line: int | None, text: str, *, at: str = "", chosen: bool = False, why: str = "", language: str = "", complete: bool = True, form: str = "", inner: int | None = None, under: Iterable[str] = ()) -> dict[str, Any]:
        """`inner` is the line in the text that was read out of a file without lines."""
        beside = around(self.view(source), path, line or inner)
        return {"text": text[:LONGEST], "file": f"{source}/{path}", "line": line, "at": at, "source": source, "role": self.roles.get(source, ""), "decides": source in self.near.deciding, "chosen": chosen, "language": language, "around": beside, "under": list(under),
                **({"why": why} if why else {}), **({"form": form} if form else {}), **({} if complete and len(text) <= LONGEST else {"complete": False}), **_spoken(f"{text}\n{beside}")}

    def chosen(self, wait: Wait) -> list[dict[str, Any]]:
        """What the rules compared the statement with."""
        rows = []
        for item in self.worker.assess(wait.occurrence) if wait.asks in ("statement", "unlinked") else ():
            aside = {c.ref: why for c, why in item.ruling.set_aside} if item.ruling else {}
            for one in item.records:
                if one.kind != "evidence" or one.status not in ("resolved", "moved") or one.locator is None or not one.locator.path:
                    continue
                selector = self.store.get(one.selector)
                if selector.form in ("counterpart", "file"):
                    continue
                shown = suggesting.passage(self.worker, selector, one)
                rows.append(self._passage(selector.source.partition(":")[2], one.locator.path, one.locator.line, shown.text, at=one.locator.inside, chosen=True, why=aside.get(one.ref, ""), complete=shown.complete, form=selector.form, inner=one.locator.start_line, under=one.locator.heading))
        for c in wait.comparisons:
            for ident in (c.governing, c.also):
                if ident and ident != wait.occurrence:
                    side = self.side(ident)
                    source, _, path = side["file"].partition("/")
                    rows.append(self._passage(source, path, side["line"], side["text"], at=side["at"], chosen=True, language=side["language"], inner=self.store.get(ident).locator.start_line, under=side["under"]))
        return rows

    def passages(self, wait: Wait) -> list[dict[str, Any]]:
        occurrence = self.store.get(wait.occurrence)
        rows, seen, result = self.chosen(wait), set(), []
        if occurrence.method not in PAIRED:
            claim = self.store.get(occurrence.claim)
            for item, other in self.near.counterparts(occurrence, claim):
                source, path = page_of(item)
                rows.append(self._passage(source, path, item.locator.line, other.text, at=item.locator.inside, language=item.language, why="this page in the other language, the place that fits best", inner=item.locator.start_line, under=other.context))
            if wait.asks in ("statement", "unlinked", "unclassified", "pair", "figure"):
                here = [(x["source"], x["file"].partition("/")[2], x["line"]) for x in rows]
                rows += [self._passage(p.source, p.path, p.line, p.text, at=p.at, language=p.language, why="found by its words", inner=p.inner, under=p.under) for p in self.near.near(occurrence, claim, CLOSEST if any(x["chosen"] for x in rows) else ALONE, here)]
        if wait.finding is not None:  # Neither language is wrong by itself, so what matters is what decides.
            one, other, _ = self._between(wait)
            texts = [(x["text"], x["language"]) for x in (one, other) if x["text"]]
            rows += [self._passage(p.source, p.path, p.line, p.text, at=p.at, language=p.language, why="found by its words", inner=p.inner, under=p.under) for p in self.near.about(texts, CLOSEST)]
        for row in rows:
            name = (row["file"], row["line"], row["at"], row["text"])
            if name not in seen and len(result) < PASSAGES:
                seen.add(name)
                result.append({"id": f"E{len(result) + 1}", **row})
        return result

    def hint(self, wait: Wait) -> dict[str, Any]:
        """What was said before, and by whom."""
        if wait.again:
            last = wait.decisions[0]
            return {"by": judged.AI, "says": last.verdict, "why": f"{last.actor} judged it before, and since then something changed. {wait.again} Its reason was: {last.reason}"}
        if wait.finding is not None:
            return {"by": judged.RULES, "says": "different", "why": wait.finding.actual}
        if wait.comparisons and not wait.decisions:
            told = [f"{x['relation']}: {'; '.join(comparing.told(x))}".rstrip(": ") for x in (comparing.row(self.store, c) for c in wait.comparisons)]
            return {"by": judged.RULES, "says": wait.comparisons[0].relation, "why": ". ".join(told)[:1000]}
        if wait.decisions:
            first = next((d for d in wait.decisions if d.verdict in WRONG), wait.decisions[0])
            return {"by": judged.who(first), "says": first.verdict if first.method != "unjudged" else "undecided", "why": first.reason[:1000]}
        return {"by": judged.RULES, "says": "nothing", "why": "No rule found anything that speaks of this sentence." if wait.asks == "unlinked" else "No rule could tell what kind of sentence this is."}

    def make(self, wait: Wait) -> dict[str, Any]:
        told: dict[str, Any] = {}
        if wait.finding is not None:
            one, other, _ = self._between(wait)
        else:
            one, other = self.side(wait.occurrence), None
            alone = [c for c in wait.comparisons if wait.id == c.id]
            if alone and alone[0].governing and alone[0].governing != wait.occurrence:
                other = self.side(alone[0].governing)
            if alone and alone[0].page:
                told["page"] = alone[0].page.removeprefix("source:").replace(" ", "/", 1)
            if wait.asks == "page":
                told["pages"] = [f"{s}/{p}" for s, p in ((one["file"].partition("/")[0], one["file"].partition("/")[2]), *self._compared(wait))]
        return {"id": wait.id, "revision": revision(one, other), "kind": wait.kind, "statement": one, **({"other": other} if other else {}), **told, "passages": self.passages(wait), "question": judge_texts.QUESTIONS[wait.asks], "hint": self.hint(wait)}

    def _compared(self, wait: Wait) -> list[tuple[str, str]]:
        """The page that a whole page was compared with."""
        found = [self.store.get(self.store.get(e).selector) for d in wait.decisions for e in d.evidence]
        return [(s.source.partition(":")[2], s.path) for s in found if s.form == "counterpart"]

    def revised(self, wait: Wait) -> str:
        """The revision alone."""
        if wait.finding is not None:
            one, other, _ = self._between(wait)
            return revision(one, other)
        other = next((c.governing for c in wait.comparisons if c.id == wait.id and c.governing and c.governing != wait.occurrence), None)
        return revision(self.side(wait.occurrence), self.side(other) if other else None)


def revision(one: Mapping[str, Any], other: Mapping[str, Any] | None) -> str:
    """Equal as long as the sentence and the lines beside it are the same. Evidence is looked at when an answer comes."""
    return digest([[x[k] for k in ("file", "text", "around")] for x in (one, other) if x])[:16]
