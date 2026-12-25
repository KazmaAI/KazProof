"""One piece of review work with everything that a person needs to answer it, and the answers that are possible now. Looking changes nothing."""
from __future__ import annotations

from collections.abc import Callable, Iterable, Iterator, Mapping
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from ..assist import tasks
from ..compare import marking
from ..compare.values import open_bound
from ..compare.values import show as told_value
from ..domain import records as r
from ..domain.errors import Conflict, IntegrityError, InvalidInput, NotFound
from ..domain.wire import plain, utc_text
from ..evidence.assess import Assessment, Assessor
from ..evidence import judged
from ..evidence.links import DERIVED, PAIRED, TRANSLATED, linked
from ..evidence.points import written
from ..extract.regions import PROSE
from ..extract.text import squash
from ..project import Project, load_project
from ..storage.store import Clock, Store, system_clock
from . import comparing, judge_seen, present, reviewing, ruling, searching, settling, suggesting, upcoming
from .auditing import assessor, evaluated
from .capture import current_view, latest_snapshot, read_at
from .findings import SILENT, WRONG
from .meanwhile import PEOPLE, links_of, looked_at
from .outcome import Outcome, count
from .policy import moment_of
from .tracing import title
from .workspace import open_store

VERDICTS = ("supported", "contradicted", "insufficient", "conflict")
SORTS = ("checkable", "procedure", "narrative", "example")
TRIAGE = {"confirm": "triaged", "defer": "deferred", "except": "accepted", "reopen": "open"}
FOLLOWED = {"finding": ("status", "severity", "owner", "impact"), "decision": ("verdict",), "comparison": ("status",), "claim": ("disposition",), "packet": ("status",), "binding": ("role",)}
PLACES, STEPS, DIFFERENCES = 50, 100, 200  # that are shown of one piece
AROUND = 2  # passages before and after a statement
STILL = {"became": present.STANDS}
ALSO = 5  # other documents that still say what an earlier audit had read


@dataclass
class Piece:
    """What is known about the ID that somebody named."""

    kind: str
    state: str
    status: str
    record: r.Record
    question: str | None = None
    reason: str = ""
    place: r.Occurrence | None = None  # the statement that is judged
    decision: r.Decision | None = None
    asked: Assessment | None = None  # the question with the evidence of now
    sides: list[dict[str, Any]] = field(default_factory=list)
    records: list[r.Record] = field(default_factory=list)  # whose history is told, and which an answer has to know
    more: dict[str, Any] = field(default_factory=dict)


class Desk:
    """The workspace as it lies before one person."""

    def __init__(self, store: Store, project: Project, moment: str, actor: str):
        self.store, self.project, self.moment, self.actor = store, project, moment, actor
        self.worker: Assessor = assessor(store, project, moment)
        self.today = present.newest(store)

    # Sides ---------------------------------------------------------------------------------------------------------

    def _strength(self, source: str, scope: Any = None, snapshot: str | None = None) -> dict[str, Any]:
        """What gives a document more weight than another one."""
        item = self.worker.sources.get(source) or self.store.get(source)
        taken = self.store.find(snapshot) if snapshot else latest_snapshot(self.store, source)
        scope = scope.inherit(item.scope) if scope is not None else item.scope
        return {"role": item.role, "approval": item.approval, "owner": item.owner, "from": scope.effective_from, "until": scope.effective_to, "holds_for": plain(scope.dims), "revision": taken.revision if taken else None, "captured": read_at(self.store, taken) if taken else None}

    def _around(self, source: str, at: r.Locator | None) -> dict[str, list[str]]:
        """The passages beside a statement, as a reader sees them."""
        view = current_view(self.store, source) if at and at.path and at.start_byte is not None else None
        try:
            if view is None or not view.is_document(at.path):
                return {}
            text, blocks = view.text(at.path), [b for b in view.document(at.path).blocks if b.form in PROSE and b.text.strip()]
            here = [n for n, b in enumerate(blocks) if text.byte_of(b.start) < at.end_byte and at.start_byte < text.byte_of(b.end)]
        except (KeyError, InvalidInput, NotFound, IntegrityError):
            return {}  # The document changed or cannot be read. What was recorded about it remains.
        if not here:
            return {}
        words = lambda found: [squash(b.text)[:300] for b in found]  # noqa: E731
        return {"before": words(blocks[max(0, here[0] - AROUND):here[0]]), "after": words(blocks[here[-1] + 1:here[-1] + 1 + AROUND])}

    def statement(self, ident: str, role: str) -> dict[str, Any]:
        item = self.store.get(ident)
        claim, whole = self.store.get(item.claim), item.method in PAIRED
        source, path, now = item.source.partition(":")[2], item.locator.path or item.path, self.today.of(item)
        stands = now.became == present.STANDS  # Only then its neighbours of today are its neighbours. Otherwise `today` tells what the page says.
        return {"role": role, "form": "page" if whole else "statement", "occurrence": item.id, "source": source, "path": path, "document": f"{source}/{path}", "at": item.locator.inside, "place": title(self.store, item.id), "heading": list(claim.context or item.locator.heading), "language": item.language,
                **({"text": "", "complete": True} if whole else upcoming.quoted(claim.text)), "state": item.state, "found": item.status, "ended": item.ended, "edition": item.edition, "strength": self._strength(item.source, claim.scope), **({} if whole else self._around(item.source, now.at) if stands else {"today": now.wire(source)})}

    def evidence(self, one: r.Evidence, role: str, aside: str = "") -> dict[str, Any]:
        """One piece of evidence. That from another document is a statement as well."""
        selector = self.store.get(one.selector)
        common = {"evidence": one.ref, "selector": selector.id, "is": selector.form, "read": one.status, "limitations": list(one.limitations), "set_aside": aside}
        if selector.statement:
            return {**self.statement(selector.statement, role), **common}
        words = tasks.Passage(selector.form, "") if one.status not in ("resolved", "moved") else suggesting.passage(self.worker, selector, one)
        source, at = selector.source.partition(":")[2], one.locator
        path = (at.path if at else None) or selector.path
        whole = selector.form == "counterpart"  # Two whole pages are too much to read. What differs is listed.
        return {"role": role, "form": "page" if whole else "value" if selector.form in r.VALUES else "passage", "source": source, "path": path, "document": f"{source}/{path}", "at": at.inside if at else "", "place": f"{source}/{at.label()}" if at and at.path else title(self.store, selector.id), "heading": list(at.heading) if at else [],
                "language": self._spoken(selector) if whole else "", "key": selector.key if not whole else None, "value": told_value(one.observed).strip("“”") if selector.form in r.VALUES and not isinstance(one.observed, Mapping) else None,
                **({"text": "", "complete": True} if whole else upcoming.quoted(words.text, words.complete)), "strength": self._strength(selector.source, selector.scope, one.snapshot), **common}

    def _spoken(self, selector: r.Selector) -> str:
        """The language of the page that another one is compared with."""
        view = current_view(self.store, selector.source)
        entry = view.entry(selector.path) if view else None
        return entry.language or "" if entry else ""

    # Pieces --------------------------------------------------------------------------------------------------------

    def ask(self, place: str, question: str | None) -> Assessment | None:
        return next((a for a in self.worker.assess(place) if a.question and a.question == question), None)

    def _judged(self, piece: Piece) -> None:
        """A statement and what was found about it."""
        place, piece.asked = piece.place, self.ask(piece.place.id, piece.question)
        decision = piece.decision
        found = [x for x in piece.asked.records if x.kind == "evidence"] if piece.asked else [self.store.get(e) for e in decision.evidence] if decision else []
        found = [x for x in found if self.store.get(x.selector).statement != place.id]  # The sentence stands beside it anyway, and it is no proof against itself.
        ruling = piece.asked.ruling if piece.asked else None
        aside = {c.ref: why for c, why in ruling.set_aside} if ruling else {}
        used = [c.ref for c in ruling.used] if ruling else [e.ref for e in found]
        first = sorted(found, key=lambda e: (e.ref in aside, used.index(e.ref) if e.ref in used else len(used)))
        piece.sides = [self.statement(place.id, "statement"), *(self.evidence(e, "aside" if e.ref in aside else "evidence", aside.get(e.ref, "")) for e in first)]
        piece.records += [self.store.get(r.split_ref(place.claim)[0]), place, *([decision] if decision else []), *(e for e in found if (now := self.store.find(e.id)) and now.ref == e.ref)]
        self._mark(piece)
        self._alike(piece)
        self._listed(piece, first)

    @staticmethod
    def _alike(piece: Piece) -> None:
        """Evidence that says word for word what the page says now. Nobody has to compare the two again, and an old answer about them is out of date."""
        now = piece.sides[0].get("today", piece.sides[0])
        for side in piece.sides[1:]:
            if now["text"] and side.get("text") and present.same(now["text"], side["text"]):
                side["equal"] = True

    def _mark(self, piece: Piece) -> None:
        """The values and words in which the sides differ."""
        said, stated = piece.sides[0], self.store.get(piece.place.claim).predicate
        if "today" in said:
            return  # Nobody compares words that the page does not have any more.
        others = [s for s in piece.sides[1:] if s["role"] == "evidence" and s["text"]]
        if not others or not said["text"] or (piece.decision and piece.decision.verdict not in WRONG):
            return
        marks: list[tuple[int, int]] = []
        for side in others:
            pair = next((c for c in self.store.referrers(piece.place.id, kind="comparison", role="other") if c.governing == side.get("occurrence")), None) if side.get("occurrence") else None
            if pair:
                marks += marking.spans(said["text"], said["language"], [d.other for d in pair.differences])
                side["pieces"] = marking.pieces(side["text"], marking.spans(side["text"], side["language"], [d.governing for d in pair.differences]))
                piece.more.setdefault("differences", plain(pair.differences))
            elif side.get("value") is not None:
                side["pieces"] = marking.pieces(side["text"], marking.spans(side["text"], "en", [side["value"]]))
        if stated is not None and stated.value is not None:
            marks += marking.spans(said["text"], said["language"], [told_value(stated.value, stated.unit)])
        same = next((s for s in others if s["language"] == said["language"]), None)
        if not marks and same:
            marks, there = marking.apart(said["text"], same["text"])
            same.setdefault("pieces", marking.pieces(same["text"], there))
        said["pieces"] = marking.pieces(said["text"], sorted(set(marks)))

    def _spots(self, page: r.Occurrence, one: r.Evidence, point: Any) -> dict[str, str]:
        """Where a difference stands on both sides if the files have no lines."""
        selector = self.store.get(one.selector)
        found = {"at": searching.at_line(self.today.view, selector.source, (one.locator.path if one.locator else None) or selector.path, point.line), "shown_at": searching.at_line(self.today.view, page.source, page.locator.path or page.path if page.locator else page.path, point.shown_line)}
        return {k: v for k, v in found.items() if v and not v.startswith(":")}

    def _listed(self, piece: Piece, found: Iterable[r.Evidence]) -> None:
        """The differences of two whole pages. A finding names those that it is about."""
        points = [(e, p) for e, p in searching.named(found, piece.record if piece.kind == "finding" else None, piece.decision.id if piece.decision else "")]
        if points:
            piece.more["settles"] = len(points) if piece.kind != "finding" else 1
            piece.more["points"] = [{"kind": p.kind, "severity": p.severity, "told": p.told, "written": written(p), "shown": p.shown, "line": p.line, "shown_line": p.shown_line, **self._spots(piece.place, e, p), "heading": list(p.heading), "open": p.open} for e, p in points[:DIFFERENCES]]

    def finding(self, item: r.Finding) -> Piece:
        answers = [self.store.get(d) for d in item.decisions]
        shows = (item.extra or {}).get("shows")
        first = min(answers, key=lambda a: (a.verdict not in WRONG, a.id != shows))  # After an answer about one place, the next one is shown.
        place = self.store.get(r.split_ref(first.occurrence)[0])
        piece = Piece("finding", searching.FINDINGS[item.status], item.status, item, first.question, item.actual or first.reason, place, first, records=[item])
        cause = self.store.find(item.cause) if item.cause else None
        spots = [(a, self.store.get(r.split_ref(a.occurrence)[0])) for a in answers]
        piece.more |= {"title": item.title, "severity": item.severity, "owner": item.owner, "impact": "" if item.impact in SILENT else item.impact, "until": (item.extra or {}).get("until"), "suggested_fix": item.suggested_fix, "cause": {"id": cause.id, "title": cause.title, "status": cause.status} if cause else None,
                       "note": item.reason, "places": [{"decision": a.id, "occurrence": o.id, "place": title(self.store, o.id), "verdict": a.verdict, **({"became": self.today.of(o, self.today.said(o.id)).became} if item.origin else {})} for a, o in spots[:PLACES]], "in_places": len(spots),
                       "earlier": self._earlier(item, place, first)}
        self._judged(piece)
        if piece.place.method == TRANSLATED:  # Neither language is wrong by itself. Only a document that decides can tell.
            piece.more["deciding"] = {**(plain((item.extra or {}).get(settling.MARK)) or {"original": "", "version": "", "right": "", "governing": []}), "asked": (item.extra or {}).get("difference") in settling.KINDS, "rules": settling.rules(self.store, item)}
        return piece

    def _earlier(self, item: r.Finding, place: r.Occurrence, now: r.Decision) -> dict[str, Any] | None:
        """What an earlier audit wrote down about this place, and what became of its sentence. `judged` tells whether a rule or a person here has answered since."""
        told = self.today.audited(place.id) if item.origin else None
        if told is None:
            return None
        said = self.today.said(place.id)
        found = self.today.of(place, said)
        words, there = marking.apart(said, found.text) if found.near else ([], [])
        return {"audit": told.actor.partition(":")[2], "number": item.origin.id, "at": told.decided_at, "said": said, "pieces": marking.pieces(said, words), "found": (item.extra or {}).get("actual") or "", "fix": (item.extra or {}).get("suggested_fix") or "", "places": list(told.citations), "verdict": told.verdict,
                "judged": now.basis != "imported", "became": found.became, "today": {**found.wire(place.source.partition(":")[2]), "pieces": marking.pieces(found.text, there)}, "decides": ruling.Ruling(self.store, self.project.judge).of(place, said, found), "also": [title(self.store, o.id) for o in self.today.elsewhere(place, said)[:ALSO]] if found.became != present.STANDS else []}

    def comparison(self, item: r.Comparison) -> Piece:
        state = {"open": "waiting", "closed": "closed"}.get(item.status, "answered")
        first = "first" if item.relation == "disagreement" else "governing"
        named = [(item.other, "statement"), (item.governing, first), (item.also, "also")]
        sides = [self.statement(ident, role) for ident, role in named if ident]
        for side in sides:
            said = [(d.other if side["role"] == "statement" else d.governing) for d in item.differences]
            side["pieces"] = marking.spans(side["text"], side["language"], said) if side["role"] != "also" else []
        if len(sides) > 1 and sides[0]["language"] == sides[1]["language"] and not (sides[0]["pieces"] or sides[1]["pieces"]):
            sides[0]["pieces"], sides[1]["pieces"] = marking.apart(sides[0]["text"], sides[1]["text"])
        for side in sides:
            side["pieces"] = marking.pieces(side["text"], side["pieces"])
        piece = Piece("comparison", state, item.status, item, item.question, "; ".join(comparing.told(comparing.row(self.store, item))), self.store.get(item.other or item.governing), sides=sides, records=[item])
        records = [self.store.get(i) for i, _ in named if i]
        piece.records += [*records, *(self.store.get(r.split_ref(o.claim)[0]) for o in records)]
        piece.more |= {"relation": item.relation, "rule": item.rule, "since": item.since, "page": (item.page or "").removeprefix("source:").replace(" ", "/", 1) or None, "differences": plain(item.differences), "together": len(comparing.alike(self.store, item)) if item.status != "closed" else 1}
        if item.status == "closed":
            piece.more["newer"] = [c.id for c in self.store.referrers(piece.place.id, kind="comparison") if c.status != "closed" and c.relation in comparing.WORK]
        return piece

    def answered(self, item: r.Decision, packet: r.Packet | None = None) -> Piece:
        """A question about one statement: open, or with the answer of a person."""
        place = self.store.get(r.split_ref(item.occurrence)[0])
        waits = item.method == "unjudged" or item.verdict == "insufficient" and item.method not in judged.SPOKEN
        kind = "recheck" if packet else ("uncertain" if place.method in PAIRED else "undecided") if waits else searching.DECIDED
        piece = Piece(kind, "waiting" if packet or waits else "answered", item.verdict, packet or item, item.question, packet.reason if packet else item.reason, place, item, records=[packet] if packet else [])
        self._judged(piece)
        piece.more["findings"] = [f.id for f in self.store.referrers(item.id, kind="finding", role="decisions") if searching.FINDINGS[f.status] != "closed"]
        return piece

    def packet(self, item: r.Packet) -> Piece:
        decision = next((self.store.get(r.split_ref(i)[0]) for i in item.items if i.startswith("decision:")), None)
        place = self.store.get(next(r.split_ref(i)[0] for i in item.items if i.startswith("occ:")))
        if decision is None:
            piece = Piece("recheck", "waiting", item.status, item, reason=item.reason, place=place, records=[item])
            self._judged(piece)
        else:
            piece = self.answered(decision, item)
        piece.status = item.status
        if item.status not in ("open", "claimed"):
            piece.state, piece.more["newer"] = "closed", [decision.id] if decision else []
        return piece

    def sentence(self, item: r.Occurrence) -> Piece:
        """What kind of statement this is."""
        claim = self.store.get(r.split_ref(item.claim)[0])
        open_ = claim.disposition == "unclassified"
        piece = Piece("unclassified", "waiting" if open_ else "answered", claim.disposition, claim, None, (claim.extra or {}).get("why") or "", item, sides=[self.statement(item.id, "statement")], records=[claim, item])
        found = [a for a in self.worker.assess(item.id) if a.decision and self.store.find(a.decision.id)]
        piece.more["decisions"] = [{"id": a.decision.id, "question": a.question, "verdict": a.decision.verdict} for a in found]
        self._linked(piece, claim)
        return piece

    def _named(self, selector: r.Selector, found: r.Evidence | None = None) -> str:
        """The place as it is called now. If it is gone, as it was called when somebody named it."""
        at = found.locator if found is not None and (selector.at or selector.form == "lines") else None
        if at is not None and at.path and at.start_line:
            source = selector.source.partition(":")[2]
            return f"{source}/{at.label()}" if selector.at else f"{source}/{at.path}:{'-'.join(map(str, dict.fromkeys((at.start_line, at.end_line or at.start_line))))}"
        return title(self.store, selector.id) + (f":{'-'.join(map(str, dict.fromkeys(selector.lines)))}" if selector.form == "lines" else "")

    def _linked(self, piece: Piece, claim: r.Claim) -> None:
        """The evidence that is named for a statement, and what the next check makes of it. The check itself decides with the documents as they are then."""
        links = []
        for binding in sorted(judged.here(linked(self.store, claim.id), piece.place.id), key=lambda b: (b.question, b.role != "decisive", b.selector)):
            selector, found, why = self.worker.evidence(binding.selector)
            links.append({"selector": selector.id, "question": binding.question, "role": binding.role, "by": "rule" if binding.method == DERIVED else "ai" if binding.method == judged.METHOD else "person", "limit": selector.limit, "unsaid": selector.limit is None and selector.form in r.VALUES and open_bound(claim.predicate, selector.key), "place": self._named(selector, found), "side": self.evidence(found, "evidence") if found else None, "why": why})
        outlook = []
        for one in self.worker.assess(piece.place.id):
            if one.ruling is None or one.decision is None:
                continue  # Nothing is linked to this question any more.
            waits = one.state == "stale" or one.decision.method == "unjudged"
            outlook.append({"question": one.question, "decision": one.decision.id if self.store.find(one.decision.id) else None, "verdict": one.decision.verdict, "waits": waits, "reason": one.decision.reason, "set_aside": [{"place": c.name, "why": why} for c, why in one.ruling.set_aside]})
        places = [o for o in self.store.referrers(claim.id, kind="occurrence", role="claim") if o.state != "removed"]
        piece.more |= {"links": links, "outlook": outlook, "equal": len(places)}
        piece.records += links_of(self.store, claim.id)

    def piece(self, ident: str) -> Piece:
        item = self.store.get(r.split_ref(ident)[0])
        if item.kind == "claim":
            places = [o for o in self.store.referrers(item.id, kind="occurrence", role="claim") if o.state != "removed"]
            if not places:
                raise Conflict(f"{item.id} stands in no document any more")
            item = places[0]
        make: dict[str, Callable[[Any], Piece]] = {"finding": self.finding, "comparison": self.comparison, "decision": self.answered, "packet": self.packet, "occurrence": self.sentence}
        if item.kind not in make:
            raise InvalidInput(f"name a finding, comparison, decision, statement or recheck, {ident} is a {item.kind}")
        return make[item.kind](item)

    # Answers -------------------------------------------------------------------------------------------------------

    def _checks(self, piece: Piece) -> Iterator[tuple[str, Callable[[], Any]]]:
        """Each answer with the check that its command makes."""
        store, record = self.store, piece.record
        if piece.kind == "comparison":
            for name in ("accept", "dismiss"):
                if record.status != {"accept": "accepted", "dismiss": "dismissed"}[name]:
                    yield name, lambda name=name: comparing.answerable(record, accept=name == "accept")
            return
        if piece.kind == "finding":
            for name, status in TRIAGE.items():
                if status != record.status and (name != "confirm" or record.status == "open") and (name != "reopen" or record.status in ("triaged", "deferred", "accepted")):
                    yield name, lambda status=status: reviewing.triable(store, record, self.actor, status=status)
            yield "assign", lambda: reviewing.triable(store, record, self.actor)
            yield "withdraw", lambda: reviewing.withdrawable(store, record, self.actor)
        if piece.question:
            for verdict in VERDICTS:
                yield verdict, lambda verdict=verdict: self._decidable(piece, verdict)
        else:
            for kind in SORTS:
                if kind != record.disposition:
                    yield kind, lambda kind=kind: (reviewing.own(store, record), reviewing.sortable(store, record, kind))
        if piece.place.state != "removed" and (piece.place.status == "missing" or piece.place.status == "unresolved" and self.today.of(piece.place).became == present.CHANGED):
            yield "remove", lambda: reviewing.lost(store, [piece.place])

    def _decidable(self, piece: Piece, verdict: str) -> None:
        reviewing.current(self.store, self.project, self.moment)
        if piece.asked is None:
            raise InvalidInput(f"{piece.place.id} has no evidence for {piece.question}")
        reviewing.there([piece.asked])
        if piece.kind == "finding" and reviewing.about(piece.record):
            reviewing.asked(self.store, self.worker, piece.record)
            return
        reviewing.answered(self.store, piece.asked, verdict, "-", self.actor, utc_text(self.store.clock()))

    def answers(self, piece: Piece) -> tuple[list[str], dict[str, str]]:
        """Which answers the commands would take now, and why they would refuse the others."""
        allowed, refused = [], {}
        if piece.kind == "recheck" and piece.state == "closed":
            return allowed, refused
        for name, check in self._checks(piece):
            try:
                check()
                allowed.append(name)
            except (Conflict, InvalidInput) as why:
                refused[name] = str(why)
        return allowed, refused

    # History -------------------------------------------------------------------------------------------------------

    def history(self, piece: Piece) -> list[dict[str, Any]]:
        """Who said what, when and why, the newest first. Runs of the program are told as well, as far as they changed something."""
        steps = []
        for item in piece.records:
            before: dict[str, Any] = {}
            for old in self.store.history(item.id) if item.kind in FOLLOWED else ():
                now = {name: getattr(old, name) for name in FOLLOWED[item.kind]}
                actor, at, operation, reason = self.store.event_of(old.ref)
                person = operation in PEOPLE
                if now != before or person and operation not in ("claims", "import"):
                    steps.append((self.store.order(old.ref), {"at": at, "actor": actor, "person": person, "operation": operation, "about": item.kind, "id": old.ref, **({"place": self._named(self.store.get(item.selector))} if item.kind == "binding" else {}), "now": {k: v for k, v in now.items() if v not in (before.get(k), *SILENT)}, "reason": reason if person else getattr(old, "reason", "")}))
                before = now
        steps = [x for x in steps if x[1]["person"] or x[1]["about"] != "claim"]  # That a statement was read is no news.
        steps.sort(key=lambda x: (x[0], x[1]["id"]), reverse=True)  # Times are whole seconds, and two people can answer in one of them.
        return [x for _, x in steps[:STEPS]]


def _sure(store: Store, piece: Piece) -> str:
    """Whether a rule, a person or an earlier audit said this, or nobody."""
    if piece.kind == "comparison":
        if piece.record.role == judged.ROLE:
            return "ai"
        return "open" if piece.more["relation"] in ("unclear", "qualifier", "basis") else "rule"
    if piece.decision is None or piece.state == "waiting" and piece.kind != "finding":
        return "open"
    if judged.MARKED in (getattr(piece.record, "extra", None) or {}):
        return "person" if judged.by_person(piece.record, map(store.get, piece.record.decisions)) else "ai"
    return {"reviewed": "person", "imported": "earlier", "judged": "ai"}.get(piece.decision.basis, "rule")


def _who(store: Store, piece: Piece, judge: bool) -> str | None:
    """Who said this last, as `searching` tells it for the list."""
    if piece.kind == "finding":
        answers = [store.get(d) for d in piece.record.decisions]
        last = judged.by(piece.record, answers)
        return last if last in (judged.AI, judged.PERSON) else judged.RULES if judged.doubted(piece.record, answers, judge) else None
    if piece.kind == "comparison":
        return judged.AI if piece.record.role == judged.ROLE else judged.PERSON if piece.state == "answered" else judged.RULES if judge and piece.state == "waiting" else None
    if piece.state == "waiting":
        return judged.RULES if judge and piece.kind in searching.ASKED else None
    return judged.who(piece.decision) if piece.decision and piece.decision.basis in ("reviewed", judged.BASIS) else None


def _verdict(store: Store, piece: Piece) -> dict[str, Any] | None:
    """What the AI judge said about this piece, with its proof and with what the rules had said."""
    mark = (getattr(piece.record, "extra", None) or {}).get(judged.MARKED)
    if mark:
        return {**{k: plain(mark[k]) for k in ("verdict", "reason", "by", "at", "change", "severity", "cause", "proof", "looked", "notes")}, "before": {"says": "different", "why": piece.record.actual, "by": judged.RULES}}
    if piece.kind == "comparison":
        item = piece.record
        return {"verdict": item.reason.partition(": ")[0], "reason": item.reason.partition(": ")[2], "by": item.actor, "at": store.written(item.ref)[1], "proof": [], "before": {"says": item.relation, "why": "", "by": judged.RULES}} if item.role == judged.ROLE else None
    item = judged.last(store, piece.decision) if piece.decision else None
    if item is None and piece.decision is not None and piece.decision.basis == "reviewed":  # What the person overruled.
        item = next((x for x in reversed(store.history(piece.decision.id)) if x.basis == judged.BASIS), None)
    if item is None:
        return None
    said = item.extra or {}
    return {"verdict": item.verdict, "reason": item.reason, "by": item.actor, "at": item.decided_at, "change": said.get("change"), "severity": said.get("severity"), "cause": said.get("cause"), "proof": list(item.citations), "looked": plain(said.get("looked") or []), "notes": plain(said.get("notes") or []),
            "counts": item.id == piece.decision.id and item.rev == piece.decision.rev, "before": judged.before(store, item)}


def _suggested(desk: Desk, piece: Piece) -> dict[str, Any]:
    """What a model said. It is shown beside the evidence and never counts."""
    about = [p for p in suggesting.live(desk.store, desk.worker, only=(piece.place.id,)) if p.question == piece.question] if desk.store.count("proposal") and piece.kind != "comparison" else []
    return {"suggestions": reviewing.suggested(about), "disputed": suggesting.disputed(about)}


def show(config: Path, ident: str, *, actor: str = "operator", state_dir: Path | None = None, clock: Clock = system_clock) -> Outcome:
    """`actor` is the person who would answer. Some answers need another person than the one before."""
    project = load_project(config, state_dir=state_dir)
    moment = moment_of(project, None, clock)
    with open_store(project, clock=clock) as store:
        basis = evaluated(store)
        desk = Desk(store, project, moment, actor)
        piece = desk.piece(ident)
        allowed, refused = desk.answers(piece)
        claim = store.get(piece.place.claim)
        changed = upcoming.outdated(store, project, basis) if basis else [{"source": "", "subject": "evaluation", "reason": "missing", "detail": "nothing was evaluated yet, run kazproof audit"}]
        # A date for an exception has to lie after now and after the time for which was evaluated.
        after = max(datetime.fromisoformat(x) for x in (utc_text(clock()), basis["moment"] if basis else moment)) + timedelta(days=1)
        result = {"id": piece.place.id if piece.record.kind == "claim" else piece.record.id, "kind": piece.kind, "state": piece.state, "status": piece.status, "question": piece.question, "reason": piece.reason, "sure": _sure(store, piece),
                  "method": piece.decision.method if piece.decision else None, "verdict": piece.decision.verdict if piece.decision else None, "decided": {"by": piece.decision.actor, "at": piece.decision.decided_at, "reason": piece.decision.reason, "until": piece.decision.expires_at} if piece.decision and piece.decision.basis != "verified" else None,
                  "who": _who(store, piece, project.judge), "judged": judge_seen.Reader(store).about(piece.record, piece.decision), "judge": _verdict(store, piece), "doubted": piece.kind == "finding" and judged.doubted(piece.record, [store.get(d) for d in piece.record.decisions], project.judge), "decision": piece.decision.id if piece.decision else None, "place": piece.place.id, "claim": claim.id, "stated": {"modality": claim.modality, "disposition": claim.disposition, "polarity": claim.polarity, "conditions": list(claim.conditions), "exceptions": list(claim.exceptions)},
                  "relation": None, "sides": piece.sides, "differences": [], "points": [], "newer": [], "together": 1, **piece.more, **_suggested(desk, piece),
                  "answers": allowed, "refused": refused, "history": desk.history(piece), "seen": looked_at(store, piece.records), "evaluated": basis["moment"] if basis else None, "until_after": after.date().isoformat()}
    return Outcome("review show", result, _lines(result, changed), completeness="partial" if changed else "complete", diagnostics=changed)


def _lines(item: Mapping[str, Any], changed: list[dict[str, str]]) -> list[str]:
    short = lambda x, size=300: " ".join(x.split())[:size]  # noqa: E731
    lines = [f"{item['id']}  {item['relation'] or item['kind']}  {item['status']}", *([f"  {item['severity']}  for {item['owner']}"] if "severity" in item else []), *([f"  {short(item['reason'])}"] if item["reason"] else [])]
    lines += ["  found by rules, not judged yet"] if item["doubted"] else []
    if judge := item["judge"]:
        lines += [f"judged by AI, {judge['by']}, {judge['at'][:10]}: {judge['verdict']}{'' if judge.get('counts', True) else ' (does not count any more)'}", f"  {short(judge['reason'])}", *(f"  proof  {x[:300]}" for x in judge["proof"]), *([f"  before that: {judge['before']['says']}"] if judge["before"]["says"] else [])]
    if before := item.get("earlier"):
        when = f", {before['at'][:10]}" if before["at"] else ""
        lines += [f"Finding {before['number']} of the earlier audit {before['audit']}{when}{'' if before['judged'] else ', not judged again here'}", f"  It read: {short(before['said'])}", *([f"  It said: {short(before['found'])}"] if before["found"] else []), *(["  The sentence still stands there"] if before["became"] == present.STANDS else (f"  {x}" for x in present.told(before["today"]))), *(f"  {x}" for x in ruling.told(before["decides"])),
                  *([f"  The same sentence stands in {', '.join(before['also'])}"] if before["also"] else [])]
    for side in item["sides"]:
        lines += [f"{side['role']}  {side['place']}{'  approved' if side['strength']['approval'] == 'approved' else ''}", *([f"  {short(side['text'])}"] if side["text"] else []), *(f"  {x}" for x in present.told(side.get("today", STILL))), *(["  This says the same, word for word"] if side.get("equal") else []), *([f"  set aside: {side['set_aside']}"] if side.get("set_aside") else [])]
    lines += [f"  {p['told'][:300]}" for p in item["points"][:upcoming.PLACES]]
    if len(item["points"]) > upcoming.PLACES:
        lines.append(f"  and {count(len(item['points']) - upcoming.PLACES, 'more difference')}")
    for link in item.get("links", ()):
        lines.append(f"linked  {link['question']}: {link['place']}  {link['selector']}{'  only shown' if link['role'] == 'context' else ''}")
        lines += [reviewing.OPEN.format(key=link["side"]["key"])] if link["unsaid"] and link["side"] else []
    lines += [f"The next audit or watch answers {x['question']}: {'a person has to decide' if x['waits'] else x['verdict']}. {short(x['reason'])}" for x in item.get("outlook", ())]
    lines += [f"Possible answers: {', '.join(item['answers']) or 'none'}", *(f"  not {name}: {why}" for name, why in item["refused"].items())]
    lines += ["History", *(f"  {x['at'][:16].replace('T', ' ')}  {x['actor']}  {x['about']} {', '.join(str(v) for v in x['now'].values() if v)}  {short(x['reason'])}".rstrip() for x in item["history"])]
    return [*lines, *(f"Incomplete: {x['detail']}" for x in changed)]
