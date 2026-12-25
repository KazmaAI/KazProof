"""The findings of an earlier audit by the numbers that it gave them, with what became of each. Looking changes nothing."""
from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import Any

from ..domain import records as r
from ..domain.errors import InvalidInput
from ..evidence import judged
from ..evidence.links import decisions
from ..evidence.stated import METHOD, NEEDS_EVIDENCE
from ..extract.text import fold
from ..project import load_project
from ..report.view import numbered
from ..storage.store import Clock, Store, system_clock
from . import judge_seen, present, ruling, upcoming
from .auditing import evaluated, waiting
from .outcome import Outcome, count, table
from .reader import Reader
from .searching import FINDINGS, TOLD
from .tracing import title
from .workspace import open_store

SHOWN, MOST = 50, 500
WORDS = {present.STANDS: "the sentence still stands there", present.CHANGED: "the sentence is not on the page now", present.GONE: "the page is not in the source now", present.UNREAD: "nobody can tell"}
WRONG, UNSURE, RIGHT, NOBODY = "wrong", "unsure", "right", "nobody"
ANSWERS = (WRONG, UNSURE, RIGHT, NOBODY)  # what the AI judge or a person says about it today
SAID = {WRONG: "wrong today", UNSURE: "nobody can tell from the documents", RIGHT: "not wrong today", NOBODY: "nobody has judged the sentence of today"}
_KIND = {x: WRONG for x in judge_seen.WRONG} | {"insufficient": UNSURE, "partial": UNSURE}


class Judged:
    """What the AI judge or a person said about the sentence that stands today where an earlier audit had read one."""

    def __init__(self, store: Any):
        self.store, self.reader = store, judge_seen.Reader(store)
        again = {i.partition("@")[0] for found in waiting(store).values() for p in found for i in p.items}  # What waits again has no answer now.
        self._said: dict[str, list[r.Decision]] = defaultdict(list)
        for item in decisions(store):
            if item.id not in again and item.basis in ("reviewed", judged.BASIS):
                self._said[r.split_ref(item.occurrence)[0]].append(item)
        self._there: dict[tuple[str, str], list[tuple[int, int, str]]] = defaultdict(list)
        for ident, source, path, place, start, end, state, status in store.values("occurrence", "source", "path", "locator.path", "locator.start_byte", "locator.end_byte", "state", "status", method=METHOD):
            if start is not None and state != "removed" and status == "resolved":
                self._there[source, place or path].append((start, end, ident))

    def of(self, item: r.Occurrence, now: present.Now, decides: Mapping[str, Any] | None = None) -> dict[str, Any] | None:
        """`old` is true if the answer is about the old sentence itself. If nothing is like it, but another sentence of the page has the old value and a document speaks against it, the answer is about that one. Of a row or a sentence with several statements the gravest answer counts, and none as long as one of them has no answer that says it is wrong."""
        if old := now.became == present.STANDS or now.became == present.UNREAD and bool(now.text):
            found = self._said.get(item.id, [])
        elif decides and decides["says"] == ruling.WORDS:
            found = [d for x in decides["pairs"] for d in self._said.get(self.store.get(x["comparison"]).other, ())]
        elif now.became == present.CHANGED and now.text and now.at is not None and now.at.start_byte is not None:
            here = [i for a, b, i in self._there.get((item.source, now.path), ()) if a < now.at.end_byte and now.at.start_byte < b]
            found = [d for i in here for d in self._said.get(i, ())]
            if not any(_KIND.get(d.verdict) == WRONG for d in found) and any(i not in self._said and self.store.get(self.store.get(i).claim).disposition in NEEDS_EVIDENCE for i in here):
                return None
        else:
            return None
        told = [self._told(d) for d in found]
        best = min(told, key=lambda x: ANSWERS.index(x["kind"]), default=None)
        return {"old": old, **best} if best else None

    def _told(self, item: r.Decision) -> dict[str, Any]:
        row = self.reader.decision(item) or {}
        proof = [{k: x.get(k) for k in ("file", "line", "place", "text")} for x in row.get("proof", ())]
        return {"kind": _KIND.get(item.verdict, RIGHT), "who": judged.who(item), "by": item.actor, "verdict": item.verdict, "reason": item.reason, "proof": proof}


def _place(store: Any, today: present.Today, decided: ruling.Ruling, heard: Judged, decision: r.Decision) -> dict[str, Any]:
    item = store.get(r.split_ref(decision.occurrence)[0])
    said, source = today.said(item.id), item.source.partition(":")[2]
    now = today.of(item, said)
    pairs = decided.of(item, said, now)
    return {"occurrence": item.id, "place": title(store, item.id), "language": item.language, "said": said, "became": now.became, "today": now.wire(source), "verdict": decision.verdict, "judged": decision.basis != "imported", "decides": pairs, "answer": heard.of(item, now, pairs),
            "also": [title(store, o.id) for o in today.elsewhere(item, said)[:upcoming.PLACES]] if now.became != present.STANDS else []}


def _row(store: Any, today: present.Today, decided: ruling.Ruling, heard: Judged, item: r.Finding) -> dict[str, Any]:
    places = [_place(store, today, decided, heard, store.get(d)) for d in item.decisions]
    states = {x["became"] for x in places}
    kinds = {x["answer"]["kind"] if x["answer"] else NOBODY for x in places}  # Only if nothing is wrong and nothing is open, all of it is right.
    told = item.extra or {}
    return {"id": item.id, "number": item.origin.id, "audit": item.origin.namespace, "title": item.title, "severity": item.severity, "owner": item.owner, "state": FINDINGS[item.status], "status": item.status, "reason": item.reason,
            "found": told.get("actual") or "", "fix": told.get("suggested_fix") or "", "became": next(x for x in present.BECAME if x in states), "answer": next(x for x in (WRONG, NOBODY, UNSURE, RIGHT) if x in kinds), "places": places}


def _answered(found: Mapping[str, Any] | None) -> list[str]:
    if not found:
        return []
    who = "The AI judge" if found["who"] == "ai" else found["by"]
    return [f"{who} says about {'this sentence' if found['old'] else 'the sentence of today'}: {found['verdict'].replace('_', ' ')}. {' '.join(found['reason'].split())[:300]}"]


def _words(row: Mapping[str, Any]) -> str:
    return fold(" ".join([row["number"], row["id"], row["title"], row["found"], *(x for p in row["places"] for x in (p["place"], p["said"], p["today"]["text"]))]))


def _all(store: Store, judge: bool) -> list[dict[str, Any]]:
    reader = Reader(store)
    today, decided, heard = present.newest(reader), ruling.Ruling(reader, judge), Judged(reader)
    rows = [_row(reader, today, decided, heard, f) for f in reader.heads("finding") if f.origin is not None]
    reader.share()
    return sorted(rows, key=lambda x: (x["audit"], numbered(x["number"])))


def listing(config: Path, *, audit: str | None = None, became: Iterable[str] = (), answer: Iterable[str] = (), text: str = "", skip: int = 0, limit: int = SHOWN, state_dir: Path | None = None, clock: Clock = system_clock) -> Outcome:
    """`audits` counts every earlier audit in the project, `counts` what the other choices leave of each state, and `answers` the same of what the AI judge or a person says."""
    if not 1 <= limit <= MOST or skip < 0:
        raise InvalidInput(f"--limit expects a number from 1 to {MOST}, and --skip one from 0")
    chosen, wanted, words = frozenset(became), frozenset(answer), fold(text).split()
    project = load_project(config, state_dir=state_dir)
    with open_store(project, clock=clock) as store:
        every = _all(store, project.judge)
        basis = evaluated(store)
        changed = upcoming.outdated(store, project, basis) if basis else []
    audits = Counter(x["audit"] for x in every)
    unmapped = sum(any(p["today"]["unmapped"] for p in x["places"]) for x in every)
    fitting = [x for x in every if audit in (None, x["audit"]) and all(w in _words(x) for w in words)]
    counts = Counter(x["became"] for x in fitting if not wanted or x["answer"] in wanted)
    answers = Counter(x["answer"] for x in fitting if not chosen or x["became"] in chosen)
    rows = [x for x in fitting if (not chosen or x["became"] in chosen) and (not wanted or x["answer"] in wanted)]
    shown = rows[skip:skip + limit]
    left = max(0, len(rows) - skip - len(shown))
    result = {"findings": shown, "total": len(rows), "skip": skip, "left": left, "counts": {k: counts[k] for k in present.BECAME if counts[k]}, "answers": {k: answers[k] for k in ANSWERS if answers[k]}, "audits": dict(audits), "unmapped": unmapped, "evaluated": basis["moment"] if basis else None}
    lines = [count(len(rows), "finding") + " of an earlier audit", *(f"  {x}" for x in table((WORDS[k], n) for k, n in result["counts"].items())), "What the AI judge or a person says:", *(f"  {x}" for x in table((SAID[k], n) for k, n in result["answers"].items()))] if every else ["No earlier audit was imported into this project"]
    if audit is not None and audit not in audits and audits:
        lines.append(f"No earlier audit here is called {audit}, only {', '.join(audits)}")
    for row in shown:
        lines += ["", f"{row['number']}  {row['severity']}  {row['status']}  {TOLD[row['became']]}", f"  {row['title'][:160]}"]
        for place in row["places"][:upcoming.PLACES]:
            lines += [f"  {place['place']}  {' '.join(place['said'].split())[:200]}", *(f"    {x}" for x in (*present.told(place["today"]), *ruling.told(place["decides"]), *_answered(place["answer"]))), *([f"    The same sentence stands in {', '.join(place['also'])}"] if place["also"] else [])]
        lines += [f"  and {len(row['places']) - upcoming.PLACES} more places"] if len(row["places"]) > upcoming.PLACES else []
        lines.append(f"  {row['id']}")
    lines += ["", f"{left} more, go on with --skip {skip + len(shown)}"] if left else []
    if unmapped:
        lines += ["", f"The import did not say which source holds the documents of {count(unmapped, 'finding')}. Import the same audit again with --map"]
    if every:
        lines += ["", "What became of a sentence compares only words. A sentence that is not there any more can be corrected, moved or only put in another way"]
    return Outcome("review earlier", result, lines, completeness="partial" if changed else "complete", diagnostics=changed, suppressed=left)
