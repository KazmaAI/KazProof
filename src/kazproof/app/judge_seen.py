"""What the AI judge said, for somebody who wants to look at it: by cause, the gravest first, each answer with its sentence, its proof and what the rules had said. Looking changes nothing."""
from __future__ import annotations

from collections import Counter
from collections.abc import Callable, Iterable, Mapping
from pathlib import Path
import re
from typing import Any

from ..compare import marking
from ..domain import records as r
from ..domain.errors import InvalidInput
from ..domain.wire import plain
from ..evidence import judged
from ..evidence.links import PAIRED, decisions
from ..evidence.points import said_of
from ..extract.text import squash
from ..project import load_project
from ..storage.store import Clock, Store, system_clock
from . import judge_queue, upcoming
from .auditing import CHECKS, evaluated, waiting
from .outcome import Outcome, count
from .reader import Quick
from .tracing import title
from .workspace import made, open_store

WHICH = {"wrong": ("contradicted", "conflict", "different"), "true": ("supported", "same"), "unrelated": ("unrelated",), "noclaim": ("no_claim",), "nothing": ("insufficient",), "partial": ("partial",)}
MORE = ("disagree", "overruled")
SAYS = ("supported", "contradicted", "insufficient", "conflict", "partial", "no_claim")  # what `kazproof review decide` takes
KINDS = (*WHICH, *MORE)
WRONG = WHICH["wrong"]
_NUMBER = re.compile(r"\d+(?:[.,:]\d+)*")
PLACES, SHOWN, MOST = 25, 20, 100  # places of one cause that are listed, causes of one part
_CITED = re.compile(r"(?s)(?P<file>.+?)(?::(?P<line>\d+)| (?P<at>[^“]+))?: “(?P<quote>.*)”")


def _proof(text: str) -> dict[str, Any]:
    """A citation as `judge record` writes it, in its parts."""
    found = _CITED.fullmatch(text)
    if found is None:
        return {"file": "", "line": None, "place": "", "text": text}
    file, line, at = found["file"], found["line"], found["at"]
    return {"file": file, "line": int(line) if line else None, "place": f"{file}:{line}" if line else f"{file} {at}" if at else file, "text": found["quote"]}


def _values(text: str, other: str) -> list[tuple[int, int]]:
    """The numbers that only this one of two texts has. A reader looks for them first."""
    known = set(_NUMBER.findall(other))
    return [m.span() for m in _NUMBER.finditer(text) if m[0] not in known]


def _marked(said: dict[str, Any], proofs: list[dict[str, Any]], wrong: bool) -> None:
    """The words that decide it: the numbers in which both differ, or the words that only one of two similar sentences has."""
    marks: list[tuple[int, int]] = []
    for one in proofs if wrong else ():
        mine, theirs = _values(said["text"], one["text"]), _values(one["text"], said["text"])
        if not mine or not theirs:
            mine, theirs = marking.apart(said["text"], one["text"])
        one["pieces"], marks = marking.pieces(one["text"], sorted(theirs)), marks + mine
    joined: list[tuple[int, int]] = []
    for start, end in sorted(marks):
        joined = [*joined[:-1], (joined[-1][0], max(end, joined[-1][1]))] if joined and start <= joined[-1][1] else [*joined, (start, end)]
    said["pieces"] = marking.pieces(said["text"], joined)


class Reader:
    def __init__(self, store: Any, *, short: bool = False):
        self.store, self.short = store, short  # `short` tells only what was said, for whoever counts. It reads no sentence and no proof.
        self.known = store.memory("opposites", named=True) if short and isinstance(store, Quick) else None  # A finding names the answer that it is about.

    def _row(self, ident: str, piece: str, place: r.Occurrence, *, verdict: str, reason: str, agent: str, at: str | None, extra: Mapping[str, Any], proof: Iterable[str], rules: Mapping[str, Any], text: str = "", parts: Iterable[r.Part] = (), person: dict[str, Any] | None = None, ok: str = "", seen: Iterable[str] = (), other: str = "") -> dict[str, Any]:
        if self.short:
            return {"id": ident, "piece": piece, "verdict": verdict, "rules": dict(rules), "person": person}
        where = title(self.store, place.id)
        said = {"text": text or self.store.get(place.claim).text, "place": where, "file": f"{place.source.partition(':')[2]}/{place.locator.path or place.path}", "line": place.locator.line, "language": place.language}
        proofs = [_proof(x) for x in proof]
        _marked(said, proofs, verdict in WRONG)
        change = extra.get("change") or "none"
        return {"id": ident, "decision": ident, "piece": piece, "verdict": verdict, "severity": extra.get("severity") or "", "change": change, "correct": {"page": said["file"], "other": other}.get(change, "") if verdict in WRONG else "", "cause": extra.get("cause") or "", "reason": reason, "agent": agent, "at": at, **said, "proof": proofs, "looked": list(extra.get("looked") or ()), "notes": list(extra.get("notes") or ()),
                "parts": [{"text": p.subject, "verdict": p.verdict, "reason": p.reason} for p in parts], "rules": dict(rules), "person": person, "agree": ok, "seen": list(seen)}

    def said(self, head: r.Decision) -> r.Decision | None:
        """What the judge said about it, also if a person answered since."""
        if head.basis == judged.BASIS:
            return head
        return next((x for x in reversed(self.store.history(head.id)) if x.basis == judged.BASIS), None) if head.basis == "reviewed" and head.rev > 1 else None

    def decision(self, head: r.Decision) -> dict[str, Any] | None:
        """The verdict about a statement, also if a person has decided after it."""
        said = self.said(head)
        if said is None:
            return None
        place, extra = self.store.get(r.split_ref(head.occurrence)[0]), plain(said.extra) or {}
        if place.method in PAIRED or place.state == "removed" or extra.get("differences"):
            return None  # Its differences are told one by one.
        found = self.store.find(r.make_id("finding", head.id))
        waits = found is not None and found.status == "open"
        person = {"by": head.actor, "verdict": head.verdict, "reason": head.reason, "at": head.decided_at} if head.basis == "reviewed" else self._confirmed(found)
        return self._row(head.id, found.id if found is not None and found.status not in r.IDLE else head.id, place, verdict=said.verdict, reason=said.reason, agent=said.actor, at=said.decided_at, extra=extra, proof=said.citations, parts=said.breakdown or (), rules=judged.before(self.store, said), person=person, ok="" if person else "confirm" if waits else said.verdict if said.verdict in SAYS else "", seen=(head.ref, *([found.ref] if found is not None else [])))

    def _confirmed(self, found: r.Finding | None) -> dict[str, Any] | None:
        """Whoever confirmed the finding agreed with the judge."""
        if found is None or found.status in ("open", *r.IDLE):
            return None
        first = next((x for x in self.store.history(found.id) if x.status not in ("open", *r.IDLE)), found)
        actor, at, _, reason = self.store.event_of(first.ref)
        return {"by": actor, "verdict": "", "reason": reason, "at": at}

    def difference(self, item: r.Finding) -> dict[str, Any] | None:
        """The verdict about one difference between two languages, or between a page and its site."""
        mark = plain((item.extra or {}).get(judged.MARKED))
        if not mark:
            return None
        whole = self.store.get(mark["decision"])
        place = self.store.get(r.split_ref(whole.occurrence)[0])
        beside = next((x for e in whole.evidence if (x := self.store.get(self.store.get(e).selector)).form == "counterpart"), None)
        said = [x for ident, keys in item.extra["members"].items() for k, x in said_of(self.store.get(ident)).items() if k in keys]
        person = {k: said[0][k] for k in ("by", "verdict", "reason", "at") if k in said[0]} | {"by": said[0]["actor"]} if said else self._confirmed(item) if item.status not in ("withdrawn", "closed") else None
        return self._row(item.id, item.id, place, verdict=mark["verdict"], reason=mark["reason"], agent=mark["by"], at=mark.get("at"), extra=mark, proof=mark["proof"], rules={"says": "different", "why": item.actual or ""}, text=item.title, person=person, ok="confirm" if item.status == "open" and not person else "", seen=(item.ref,), other=f"{beside.source.partition(':')[2]}/{beside.path}" if beside is not None else "")

    def comparison(self, head: r.Comparison) -> dict[str, Any] | None:
        """The verdict about two statements of which none governs, or about something that is missing."""
        if head.status == "closed" or head.role is None and head.status == "open":
            return None
        history = self.store.history(head.id) if head.rev > 1 else [head]
        said = next((x for x in reversed(history) if x.role == judged.ROLE), None)
        if said is None:
            return None
        verdict, _, reason = said.reason.partition(": ")
        place, other = self.store.get(said.other or said.governing), self.store.get(said.governing) if said.governing and said.other else None
        actor, at = self.store.written(said.ref)
        person = {"by": head.actor, "verdict": "different" if head.status == "accepted" else "same", "reason": head.reason, "at": self.store.written(head.ref)[1]} if head.role != judged.ROLE else None
        proof = [f"{title(self.store, other.id)}: “{squash(self.store.get(other.claim).text)}”"] if other is not None and not self.short else []
        return self._row(head.id, head.id, place, verdict={"supported": "same", "contradicted": "different"}.get(verdict, verdict), reason=reason, agent=said.actor or actor, at=at, extra={"change": "none"}, proof=proof, rules={"says": said.relation, "why": ""}, person=person, ok="" if person else "accept" if said.status in ("open", "accepted") and verdict in ("different", "contradicted", "conflict") else "dismiss", seen=(head.ref,))

    def about(self, item: r.Record, decision: r.Decision | None) -> dict[str, Any] | None:
        """What the judge said about one piece of review work, whatever it is."""
        if item.kind == "comparison":
            return self.comparison(item)
        if item.kind == "finding" and judged.MARKED in (item.extra or {}):
            return self.difference(item)
        return self.decision(decision) if decision is not None and self.store.find(decision.id) else None

    def _once(self, make: Callable[[Any], dict[str, Any] | None], item: r.Record) -> dict[str, Any] | None:
        if self.known is None:
            return make(item)
        if item.id not in self.known:
            self.known[item.id] = self.store.traced(lambda: make(item))
        return self.known[item.id][1]

    def rows(self) -> list[dict[str, Any]]:
        open_ = {i.partition("@")[0] for found in waiting(self.store).values() for p in found for i in p.items}
        heads = [d for d in decisions(self.store) if d.id not in open_]  # What waits again does not count now.
        told = {c for d in heads if (said := self.said(d)) for c in ((said.extra or {}).get("comparisons") or ())}
        found = [*(self._once(self.decision, d) for d in heads if d.basis in ("reviewed", judged.BASIS)), *(self._once(self.difference, f) for f in self.store.heads("finding")), *(self._once(self.comparison, c) for c in self.store.heads("comparison") if c.id not in told)]
        return [x for x in found if x is not None]


def disagrees(row: Mapping[str, Any]) -> bool:
    """Whether the rules had thought the opposite."""
    return judged.opposed(row["rules"].get("says", ""), row["verdict"])


def opposites(store: Any, *, short: bool = False) -> list[dict[str, Any]]:
    """The answers that are the opposite of what the rules had thought, counted in one way everywhere."""
    return [x for x in Reader(store, short=short).rows() if belongs(x, "disagree")]


def overruled(row: Mapping[str, Any]) -> bool:
    said = (row["person"] or {}).get("verdict")
    return bool(said) and (said in WRONG) != (row["verdict"] in WRONG)


def belongs(row: Mapping[str, Any], which: str) -> bool:
    if which == "overruled":
        return overruled(row)
    return not overruled(row) and (disagrees(row) if which == "disagree" else row["verdict"] in WHICH[which])


def groups(rows: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    """One cause with all of its places, the gravest first, and then the one with the most places. What a person has settled comes last. The wrong sentence itself stands before a difference that only follows from it."""
    rank = lambda x: r.SEVERITIES.index(x["severity"]) if x["severity"] in r.SEVERITIES else len(r.SEVERITIES)  # noqa: E731
    found: dict[Any, list[dict[str, Any]]] = {}
    for row in rows:
        found.setdefault((squash(row["cause"]).casefold(), row["verdict"] in WRONG) if row["cause"] else row["id"], []).append(row)
    result = [{"cause": x[0]["cause"], "severity": x[0]["severity"], "places": len(x), "settled": sum(y["person"] is not None for y in x), "shown": x[:PLACES]} for x in (sorted(x, key=lambda y: (y["person"] is not None, rank(y), y["change"] not in ("page", "rule", "code"), not y["id"].startswith("decision:"), y["place"], y["id"])) for x in found.values())]
    return sorted(result, key=lambda x: (x["settled"] == x["places"], rank(x), -x["places"], x["shown"][0]["place"], x["shown"][0]["id"]))


def agents(store: Store) -> list[dict[str, Any]]:
    """Who answered, how often, and when for the last time. A name that comes again is the same agent."""
    found: dict[str, dict[str, Any]] = {}
    for run in store.runs(judged.ROLE):
        told = run.stats if isinstance(run.stats, Mapping) else {}
        if name := told.get("agent"):
            one = found.setdefault(name, {"name": name, "answers": 0, "refused": 0, "last": None})
            states = Counter(x["state"] for x in told.get("items", ()))
            one["answers"], one["refused"], one["last"] = one["answers"] + states["stored"], one["refused"] + states["refused"], run.finished_at or run.started_at
    return sorted(found.values(), key=lambda x: (x["last"] or "", x["name"]), reverse=True)


def answers(config: Path, *, which: str = "wrong", skip: int = 0, limit: int = SHOWN, state_dir: Path | None = None, clock: Clock = system_clock) -> Outcome:
    if not 0 <= limit <= MOST or skip < 0:
        raise InvalidInput(f"--limit expects a number from 0 to {MOST}")
    project = load_project(config, state_dir=state_dir)
    empty: dict[str, Any] = {"on": project.judge, "which": which, "counts": dict.fromkeys(KINDS, 0), "causes": 0, "settled": 0, "places": 0, "groups": [], "agents": [], "last": None, "checked": None, "again": 0, "outdated": False}
    if not made(project):
        return Outcome("judge answers", empty, ["Nothing was checked yet"])
    with open_store(project, clock=clock) as store:
        basis = evaluated(store)
        rows = Reader(store).rows() if project.judge and basis else []
        known, check = agents(store), store.latest(*CHECKS)
        again = sum(bool(w.again) for w in judge_queue.queue(store)) if project.judge and basis else 0
        changed = basis is not None and bool(set(upcoming.stale(store, project, basis)) - {"statements"})
    chosen = groups(x for x in rows if belongs(x, which))
    shown = chosen[skip:skip + limit]
    counts = {k: sum(belongs(x, k) for x in rows) for k in KINDS}
    result = empty | {"counts": counts, "causes": len(chosen), "settled": sum(x["settled"] == x["places"] for x in chosen), "places": sum(x["places"] for x in chosen), "groups": shown, "agents": known, "last": known[0]["last"] if known else None, "checked": check.finished_at if check else None, "again": again, "outdated": changed}
    lines = [", ".join(f"{n} {k}" for k, n in counts.items() if n) or "The judge answered nothing yet", *(y for x in shown for y in _lines(x))]
    left = len(chosen) - skip - len(shown)
    return Outcome("judge answers", result, [*lines, *([f"{left} more, go on with --skip {skip + len(shown)}"] if shown and left > 0 else [])], suppressed=max(0, left) if shown else 0)


def _lines(group: Mapping[str, Any]) -> list[str]:
    first = group["shown"][0]
    return ["", f"{group['severity'] or first['verdict']}  {group['cause'] or first['reason']}", f"  {count(group['places'], 'place')}", *(f"  {x['place']}  {x['verdict']}  {' '.join(x['text'].split())[:160]}" for x in group["shown"][:5]), *(f"  proof: {p['place']}  {' '.join(p['text'].split())[:160]}" for p in first["proof"][:3]), f"  {first['agent']}: {' '.join(first['reason'].split())[:300]}"]
