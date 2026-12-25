"""What waits for the judge, the gravest first, and packages of it by page and cause. Looking changes nothing."""
from __future__ import annotations

from bisect import insort
from collections import Counter, defaultdict
from collections.abc import Collection, Iterable, Iterator, Mapping
from dataclasses import dataclass, field
from operator import itemgetter
import re
from typing import Any

from ..assist import prose
from ..domain import records as r
from ..domain.errors import InvalidInput
from ..domain.wire import digest, plain
from ..evidence import judged
from ..evidence.assess import Assessor
from ..evidence.links import PAIRED, WITHDRAWN, names_itself
from ..evidence.points import Point, key, points_of
from ..evidence.view import View
from ..extract.quantities import facts
from ..project import Project
from ..storage.store import Store
from . import comparing, judge_texts, nearby, suggesting
from .auditing import evaluated, exemption, waiting
from .capture import current_view
from .findings import WRONG
from .following import CHECKS
from .reader import Quick

KINDS = ("contradiction", "pair", "open", "unlinked", "agreement", "across")  # the order in which the judge gets them
SHOWN, MOST = 15, 50
BESIDE = "beside"  # in `extra` of a decision: nothing decides the sentence, and its page in the other language lacks it or says something else, which was judged as a difference
ACROSS = "across"  # the ID of the question which undecided statements contradict each other, and in `extra` of a decision that this was asked
OPEN, WORDS = ("insufficient", "no_claim"), 4  # verdicts that nothing decided. Advice can contradict advice, but a heading cannot, so it needs this many words
KIND_OF = {r.prefix(k): k for k in r.KINDS}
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


class Line:
    """What waits for the judge, kept as long as the store is open. A judge asks after every page, and to read tens of thousands of records each time takes most of the time.

    After a change only the places that it touched are looked at again, whoever made it. The log of events tells which. If the documents, the last check or the history itself are others, everything is read again."""

    BESIDE = ("evidence", "selector", "proposal", "usage", "remediation", "cause", "receipt")  # Kinds that decide nothing here.
    KEPT = ("decision", "finding", "comparison", "packet", "binding")
    MANY = 5_000  # changed records from which on it is as fast to read everything

    def __init__(self, store: Store):
        self.store = store
        self.reads = 0  # how often everything was read
        self.changes: list[set[str]] = []  # the records that changed since, one entry for each time that somebody asked
        self.at: tuple[Any, ...] | None = None

    @classmethod
    def of(cls, store: Store) -> Line:
        """The one of this store, as it stands now."""
        if store.changing:  # What is written has no event yet, so nobody could tell what changed.
            line = cls(store)
            line._read()
            return line
        line = vars(store).get("judge_line")
        if line is None:
            line = vars(store)["judge_line"] = cls(store)
        line.look()
        return line

    def _now(self) -> tuple[Any, ...]:
        basis = self.store.latest(*CHECKS)
        return self.store.last_event(), basis.id if basis else "", digest(self.store.mark)

    def look(self) -> None:
        now = self._now()
        if now == self.at:
            return
        if self.at is None or now[1:] != self.at[1:] or self.store.event_digest(self.at[0][0]) != self.at[0][1] or not self._follow():
            self._read()
        self.at = now

    # Reading ------------------------------------------------------------------------------------------------------

    def _read(self) -> None:
        store = self.store
        self.reads, self.changes = self.reads + 1, []
        self.places: dict[str, r.Occurrence] = {o.id: o for o in store.heads("occurrence") if o.state != "removed"}
        self.decisions: dict[str, r.Decision] = {}
        self.findings: dict[str, r.Finding] = {}
        self.comparisons: dict[str, r.Comparison] = {}
        self.packets: dict[str, r.Packet] = {}  # open ones
        self._decided: dict[str, set[str]] = defaultdict(set)  # decisions by place
        self._newer: dict[str, set[str]] = defaultdict(set)  # decisions that replace one
        self._sides: dict[str, set[str]] = defaultdict(set)  # comparisons by place
        self._named: dict[str, set[str]] = defaultdict(set)  # findings by the decisions that they name
        self._shown: dict[str, set[str]] = defaultdict(set)  # differences by the place where they are asked
        self._asked: dict[str, set[str]] = defaultdict(set)  # packets by decision
        for kind in ("decision", "finding", "comparison"):
            for record in store.heads(kind):
                self._add(record)
        for packet in (p for found in waiting(store).values() for p in found):
            self._add(packet)
        self._needless = exemption(store, (evaluated(store) or {}).get("moment"))
        self._unknown = set(store.lookup("disposition", "unclassified", kind="claim"))
        self._pages: dict[str, tuple[tuple[str, str], tuple[str, str]] | None] = {}
        self._views: dict[str, View | None] = {}
        self._weights, self._empty = {}, set()
        for i, value, modality, polarity, text in store.values("claim", "predicate", "modality", "polarity", "text"):  # This only orders the questions, so no claim is read as a whole for it.
            self._weights[i] = 1 if value is not None or modality in ("must", "must_not") else 2 if polarity == "negative" or any(c.isdigit() for c in text) else 3
            if names_itself(text):
                self._empty.add(i)
        self._lanes: dict[bool, _Lane] = {}
        self._left: tuple[dict[str, r.Occurrence], set[str]] | None = None
        self._versions: dict[tuple[str, str], set[tuple[str, str]]] | None = None

    def _add(self, x: r.Record) -> None:
        if x.kind == "decision":
            self.decisions[x.id] = x
            self._decided[r.split_ref(x.occurrence)[0]].add(x.id)
            if x.supersedes:
                self._newer[r.split_ref(x.supersedes)[0]].add(x.id)
        elif x.kind == "finding":
            self.findings[x.id] = x
            for ref in x.decisions:
                self._named[r.split_ref(ref)[0]].add(x.id)
            if shown := self.shown(x):
                self._shown[shown].add(x.id)
        elif x.kind == "comparison":
            self.comparisons[x.id] = x
            for ident in (x.other, x.governing):
                if ident:
                    self._sides[ident].add(x.id)
        elif x.purpose == "recheck" and x.status in ("open", "claimed"):
            self.packets[x.id] = x
            for ident in _about(x):
                self._asked[ident].add(x.id)

    def _drop(self, ident: str) -> None:
        if (x := self.decisions.pop(ident, None)) is not None:
            self._decided[r.split_ref(x.occurrence)[0]].discard(ident)
            if x.supersedes:
                self._newer[r.split_ref(x.supersedes)[0]].discard(ident)
        elif (x := self.findings.pop(ident, None)) is not None:
            for ref in x.decisions:
                self._named[r.split_ref(ref)[0]].discard(ident)
            if shown := self.shown(x):
                self._shown[shown].discard(ident)
        elif (x := self.comparisons.pop(ident, None)) is not None:
            for place in (x.other, x.governing):
                if place:
                    self._sides[place].discard(ident)
        elif (x := self.packets.pop(ident, None)) is not None:
            for decision in _about(x):
                self._asked[decision].discard(ident)

    def shown(self, x: r.Finding) -> str:
        """Where a difference between two languages is asked."""
        members = (x.extra or {}).get("members")
        shown = self.decisions.get(r.split_ref(x.extra.get("shows") or next(iter(members)))[0]) if members and x.origin is None else None
        return r.split_ref(shown.occurrence)[0] if shown is not None else ""

    def naming(self, decision: str) -> set[str]:
        """The findings that rest on a decision."""
        return self._named.get(decision, set())

    def _touching(self, ident: str) -> set[str]:
        """The places for which this record says something."""
        if (x := self.decisions.get(ident)) is not None:
            older = self.decisions.get(r.split_ref(x.supersedes)[0]) if x.supersedes else None
            return {r.split_ref(d.occurrence)[0] for d in (x, older) if d is not None} | {place for f in self._named[ident] if (place := self.shown(self.findings[f]))}
        if (x := self.findings.get(ident)) is not None:
            return {r.split_ref(self.store.get(d).occurrence)[0] for d in x.decisions} | ({place} if (place := self.shown(x)) else set())
        if (x := self.comparisons.get(ident)) is not None:
            return {i for i in (x.other, x.governing) if i}
        if (x := self.packets.get(ident)) is not None:
            return {r.split_ref(d.occurrence)[0] for i in _about(x) if (d := self.decisions.get(i)) is not None}
        return set()

    def _follow(self) -> bool:
        """Read what changed since the last time. False if that is not enough."""
        changed = self.store.touched(self.at[0][0])[0]
        if len(changed) > self.MANY:
            return False
        fresh: dict[str, r.Record | None] = {}
        for ident in changed:
            kind = KIND_OF.get(ident.partition(":")[0], "")
            if kind in self.BESIDE:
                continue
            record = self.store.find(ident)
            if kind not in self.KEPT or kind == "binding" and (record is None or self.store.get(record.selector).form == "counterpart"):
                return False
            if kind != "binding":
                fresh[ident] = record
        if not fresh:  # Such as what a request costs.
            return True
        order = sorted(fresh, key=lambda i: (KIND_OF[i.partition(":")[0]] != "decision", i))  # The others name decisions.
        touched = {place for i in order for place in self._touching(i)}
        for ident in reversed(order):
            self._drop(ident)
        for ident in order:
            if (record := fresh[ident]) is not None:
                self._add(record)
        touched |= {place for i in order for place in self._touching(i)}
        beside = {i for place in touched for c in self._sides.get(place, ()) for i in (self.comparisons[c].other, self.comparisons[c].governing) if i}  # Whether a person has spoken about one side also counts for the other one.
        for lane in self._lanes.values():
            lane.again(touched | beside)
        self._left = None
        self.changes.append(changed)
        return True

    # What is asked ------------------------------------------------------------------------------------------------

    def current(self, ident: str) -> list[r.Decision]:
        """The answers about a place that count, as `links.decisions` tells them."""
        return [self.decisions[i] for i in sorted(self._decided.get(ident, ())) if self.decisions[i].method != WITHDRAWN and not any(x != i and r.split_ref(self.decisions[x].occurrence)[0] in self.places for x in self._newer.get(i, ()))]

    def _finding(self, decision: r.Decision) -> r.Finding | None:
        return self.findings.get(r.make_id("finding", decision.id))

    def settled(self, ident: str) -> bool:
        """Whether a person has spoken about a statement: with a decision, or by confirming what a rule had found. After a correction, the judge looks at the new words."""
        return any(d.basis == "reviewed" or d.basis != judged.BASIS and d.verdict in WRONG and (found := self._finding(d)) is not None and found.status not in ("open", "awaiting_verification", "closed", "withdrawn", "uncompared") for d in self.current(ident))

    def _again(self, decision: str) -> str:
        """Why it has to be looked at again."""
        found = sorted((self.packets[i] for i in self._asked.get(decision, ())), key=lambda p: (p.status == "claimed", p.id))
        return found[-1].reason if found else ""

    def pages(self, ident: str) -> tuple[tuple[str, str], tuple[str, str]] | None:
        """The two pages of a statement about whole pages."""
        if ident not in self._pages:
            place, known = self.places[ident], self.store.memory("pages", named=True) if isinstance(self.store, Quick) else {}  # A new link names the claim.
            if ident not in known:
                known[ident] = {r.split_ref(place.claim)[0]}, compared(self.store, place)
            self._pages[ident] = known[ident][1]
        return self._pages[ident]

    def versions(self) -> dict[tuple[str, str], set[tuple[str, str]]]:
        if self._versions is None:
            self._versions = joined(x for i, o in self.places.items() if o.method in PAIRED and (x := self.pages(i)) is not None)
        return self._versions

    def unread(self, ident: str) -> bool:
        """Whether one of the two pages of a statement about whole pages could not be read, such as an encrypted one. Nobody can compare it then."""
        for source, path in self.pages(ident) or ():
            if source not in self._views:
                self._views[source] = current_view(self.store, r.named_id("source", source))
            view = self._views[source]
            if view is not None and path in view.entries and view.unread(path):
                return True
        return False

    def _weigh(self, place: r.Occurrence) -> int:
        """A sentence that states a number or a duty is more often wrong, and it matters more."""
        return self._weights[r.split_ref(place.claim)[0]]

    def asks(self, ident: str, judged_too: bool) -> list[Wait]:
        """The questions that are asked at one place."""
        place, result = self.places[ident], {}
        if r.split_ref(place.claim)[0] in self._empty or place.method in PAIRED and self.unread(ident):
            return []
        current, settled = self.current(ident), self.settled(ident)
        for d in current:
            if settled or place.status != "resolved" and place.method not in PAIRED:
                continue
            again = self._again(d.id) if d.basis == judged.BASIS else ""
            if d.basis == judged.BASIS and not again and not judged_too or d.verdict == "out_of_scope":
                continue
            if place.method in PAIRED:
                if d.verdict in ("insufficient", "partial") or again or d.basis == judged.BASIS and "differences" not in (d.extra or {}):
                    result[ident] = Wait(ident, "open", "page", ident, [d], again=again)
                continue
            kind = "open" if again or d.method == "unjudged" else "contradiction" if d.verdict in WRONG else "agreement" if d.verdict in ("supported", "partial") else "open"
            one = result.setdefault(ident, Wait(ident, kind, "statement", ident, grade=r.SEVERITIES.index(found.severity) if (found := self._finding(d)) is not None else 2))
            one.decisions.append(d)
            one.again = one.again or again
            if KINDS.index(kind) < KINDS.index(one.kind):
                one.kind = kind
            one.cause = one.cause or (digest([sorted(e.partition("@")[0] for e in d.evidence), d.verdict])[:16] if kind == "contradiction" and d.evidence else "")
        beside = False
        for c in (self.comparisons[i] for i in sorted(self._sides.get(ident, ()))):
            beside = beside or c.other == ident and comparing.is_beside(c)
            sides = [i for i in (c.other, c.governing) if i]
            if sides[0] != ident or c.status != "open" and c.role != judged.ROLE or c.status == "closed" or c.role == judged.ROLE and not judged_too:
                continue  # A person answered it, or the judge confirmed it already and it waits for a correction.
            if any(i not in self.places or self.settled(i) for i in sides):
                continue
            if c.rule and c.governing and c.other and c.relation in comparing.PAIRED:
                kind = SAYS.get(c.relation, "open")
                if place.method in PAIRED:
                    result.setdefault(ident, Wait(ident, "open", "page", ident)).comparisons.append(c)  # No rule can say anything about two whole pages.
                    continue
                one = result.setdefault(ident, Wait(ident, kind, "statement", ident))
                one.comparisons.append(c)
                if KINDS.index(kind) < KINDS.index(one.kind):
                    one.kind = kind
                if kind == "contradiction":
                    one.cause = _cause(c)
            elif c.relation in comparing.WORK:
                result[c.id] = Wait(c.id, "pair" if c.relation == "disagreement" else "open", PAIRS.get(c.relation, "pair"), ident, comparisons=[c], cause=_cause(c) if c.relation == "disagreement" else "")
        if ident not in result and not current and place.method not in PAIRED and place.status == "resolved":
            if r.split_ref(place.claim)[0] in self._unknown:
                result[ident] = Wait(ident, "open", "unclassified", ident)
            elif not beside and not self._needless(place):
                result[ident] = Wait(ident, "unlinked", "unlinked", ident, grade=self._weigh(place))
        for f in (self.findings[i] for i in sorted(self._shown.get(ident, ()))):
            mark = judged.MARKED in (f.extra or {})
            if judged.by_person(f, map(self.store.get, f.decisions)):
                continue  # A person spoke of this difference, whatever else the pages say differently.
            if not settled and f.status in (("open", "withdrawn") if judged_too else ("open",)) and (judged_too if mark else f.status == "open"):
                result[f.id] = Wait(f.id, "pair", "languages", ident, finding=f, grade=r.SEVERITIES.index(f.severity))
        return list(result.values())

    def queue(self, judged_too: bool) -> list[Wait]:
        if judged_too not in self._lanes:
            self._lanes[judged_too] = _Lane(self, judged_too)
        found = self._lanes[judged_too].found()
        if not judged_too and not found and (fresh := self.undecided()[1]):  # The last question of all, because a page alone cannot show that another one says something else.
            return [Wait(ACROSS, "across", "across", min(fresh))]
        return list(found)

    def undecided(self) -> tuple[dict[str, r.Occurrence], set[str]]:
        if self._left is None:
            self._left = self._undecided()
        return dict(self._left[0]), set(self._left[1])

    def _undecided(self) -> tuple[dict[str, r.Occurrence], set[str]]:
        found, fresh = {}, set()
        for d in (d for i in sorted(self.decisions) for d in [self.decisions[i]] if d.basis == judged.BASIS):
            done = (d.extra or {}).get(ACROSS)
            place = self.places.get(r.split_ref(d.occurrence)[0])
            if place is None or d.verdict not in OPEN and not (d.verdict == "conflict" and done) or self._asked.get(d.id) or all(d.id != x.id for x in self.current(place.id)) or self.settled(place.id):
                continue
            if d.verdict == "no_claim" and not _binds(self.store.get(place.claim)):
                continue
            if place.status != "resolved" or place.method in PAIRED:
                continue
            found[place.id] = place
            if not done and not (d.extra or {}).get(BESIDE):
                fresh.add(place.id)
        if fresh:
            groups = self.versions()
            if len({min(groups.get(page_of(o), {page_of(o)})) for o in found.values()}) < 2:
                return {}, set()
        return found, fresh


class _Lane:
    """The questions in their order, with or without those that the judge answered."""

    def __init__(self, line: Line, judged_too: bool):
        self.line, self.judged_too = line, judged_too
        self.busy: Counter[tuple[str, str]] = Counter()  # sentences and differences that wait, by page
        self._found: list[Wait] | None = None
        self.rows = sorted(self._asked(line.places), key=itemgetter(0))

    def _asked(self, idents: Iterable[str]) -> Iterator[tuple[tuple[Any, ...], Wait]]:
        for ident in idents:
            if (place := self.line.places.get(ident)) is not None:
                for w in self.line.asks(ident, self.judged_too):
                    self.busy[page_of(place)] += w.asks != "page"
                    yield w.order(place), w

    def again(self, idents: set[str]) -> None:
        kept = []
        for row in self.rows:
            if row[1].occurrence in idents:
                self.busy[page_of(self.line.places[row[1].occurrence])] -= row[1].asks != "page"
            else:
                kept.append(row)
        for row in self._asked(idents):
            insort(kept, row, key=itemgetter(0))
        self.rows, self._found = kept, None

    def found(self) -> list[Wait]:
        if self._found is None:  # Whether two pages say the same follows from the answers about their sentences, so nobody is asked before those are there.
            self._found = [w for _, w in self.rows if w.asks != "page" or self.judged_too or not any(self.busy[p] > 0 for p in self.line.pages(w.occurrence) or ())]
        return self._found


def _binds(claim: r.Claim) -> bool:
    """Whether advice or an example names a value or tells somebody what to do. Only then something can contradict it."""
    return len(re.findall(r"\w+", claim.text)) >= WORDS and (claim.disposition == "procedure" or claim.predicate is not None or claim.modality != "is" or any(f.kind != "unlimited" for f in facts(claim.text, claim.language or "en")))


def unreadable(store: Store, project: Project) -> list[dict[str, str]]:
    """Documents that nobody here can read, with the reason. Nothing is asked about them."""
    found = []
    for source in project.sources:
        view = current_view(store, r.named_id("source", source.id)) if source.role not in ("behavior", "measurement") else None
        found += [{"file": f"{source.id}/{path}", "why": why} for path in sorted(view.entries) if (why := view.unread(path))] if view is not None else []
    return found


def _about(packet: r.Packet) -> list[str]:
    return [i.partition("@")[0] for i in packet.items if i.startswith("decision:")]


def pages_with_versions(store: Store) -> dict[tuple[str, str], set[tuple[str, str]]]:
    return Line.of(store).versions()


def undecided(store: Store) -> tuple[dict[str, r.Occurrence], set[str]]:
    """Statements that nothing decides, also advice and those that contradict each other, and those of them that nobody has compared with the others yet. Both are empty if they all stand on one page."""
    return Line.of(store).undecided()


def queue(store: Store, *, judged_too: bool = False) -> list[Wait]:
    """Everything that nobody but a rule or an earlier audit has looked at. What a person decided is never handed out. `judged_too` adds what the judge answered already, so that it can correct itself."""
    return Line.of(store).queue(judged_too)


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

    def __init__(self, store: Store, project: Project, worker: Assessor, near: nearby.Nearby | None = None):
        self.store, self.project, self.worker = store, project, worker
        self.near = near or nearby.Nearby(store, project)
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
