"""The findings of an earlier audit by the numbers that it gave them, with what became of each. Looking changes nothing."""
from __future__ import annotations

from collections import Counter
from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import Any

from ..domain import records as r
from ..domain.errors import InvalidInput
from ..extract.text import fold
from ..project import load_project
from ..report.view import numbered
from ..storage.store import Clock, Store, system_clock
from . import present, ruling, upcoming
from .auditing import evaluated
from .outcome import Outcome, count, table
from .reader import Reader
from .searching import FINDINGS, TOLD
from .tracing import title
from .workspace import open_store

SHOWN, MOST = 50, 500
WORDS = {present.STANDS: "the sentence still stands there", present.CHANGED: "the sentence is not on the page now", present.GONE: "the page is not in the source now", present.UNREAD: "nobody can tell"}


def _place(store: Any, today: present.Today, decided: ruling.Ruling, decision: r.Decision) -> dict[str, Any]:
    item = store.get(r.split_ref(decision.occurrence)[0])
    said, source = today.said(item.id), item.source.partition(":")[2]
    now = today.of(item, said)
    return {"occurrence": item.id, "place": title(store, item.id), "language": item.language, "said": said, "became": now.became, "today": now.wire(source), "verdict": decision.verdict, "judged": decision.basis != "imported", "decides": decided.of(item, said, now),
            "also": [title(store, o.id) for o in today.elsewhere(item, said)[:upcoming.PLACES]] if now.became != present.STANDS else []}


def _row(store: Any, today: present.Today, decided: ruling.Ruling, item: r.Finding) -> dict[str, Any]:
    places = [_place(store, today, decided, store.get(d)) for d in item.decisions]
    states = {x["became"] for x in places}
    told = item.extra or {}
    return {"id": item.id, "number": item.origin.id, "audit": item.origin.namespace, "title": item.title, "severity": item.severity, "owner": item.owner, "state": FINDINGS[item.status], "status": item.status, "reason": item.reason,
            "found": told.get("actual") or "", "fix": told.get("suggested_fix") or "", "became": next(x for x in present.BECAME if x in states), "places": places}


def _words(row: Mapping[str, Any]) -> str:
    return fold(" ".join([row["number"], row["id"], row["title"], row["found"], *(x for p in row["places"] for x in (p["place"], p["said"], p["today"]["text"]))]))


def _all(store: Store, judge: bool) -> list[dict[str, Any]]:
    reader = Reader(store)
    today, decided = present.newest(reader), ruling.Ruling(reader, judge)
    rows = [_row(reader, today, decided, f) for f in reader.heads("finding") if f.origin is not None]
    reader.share()
    return sorted(rows, key=lambda x: (x["audit"], numbered(x["number"])))


def listing(config: Path, *, audit: str | None = None, became: Iterable[str] = (), text: str = "", skip: int = 0, limit: int = SHOWN, state_dir: Path | None = None, clock: Clock = system_clock) -> Outcome:
    """`audits` counts every earlier audit in the project, and `counts` what the other choices leave of each answer."""
    if not 1 <= limit <= MOST or skip < 0:
        raise InvalidInput(f"--limit expects a number from 1 to {MOST}, and --skip one from 0")
    chosen, words = frozenset(became), fold(text).split()
    project = load_project(config, state_dir=state_dir)
    with open_store(project, clock=clock) as store:
        every = _all(store, project.judge)
        basis = evaluated(store)
        changed = upcoming.outdated(store, project, basis) if basis else []
    audits = Counter(x["audit"] for x in every)
    unmapped = sum(any(p["today"]["unmapped"] for p in x["places"]) for x in every)
    fitting = [x for x in every if audit in (None, x["audit"]) and all(w in _words(x) for w in words)]
    counts = Counter(x["became"] for x in fitting)
    rows = [x for x in fitting if not chosen or x["became"] in chosen]
    shown = rows[skip:skip + limit]
    left = max(0, len(rows) - skip - len(shown))
    result = {"findings": shown, "total": len(rows), "skip": skip, "left": left, "counts": {k: counts[k] for k in present.BECAME if counts[k]}, "audits": dict(audits), "unmapped": unmapped, "evaluated": basis["moment"] if basis else None}
    lines = [count(len(rows), "finding") + " of an earlier audit", *(f"  {x}" for x in table((WORDS[k], n) for k, n in result["counts"].items()))] if every else ["No earlier audit was imported into this project"]
    if audit is not None and audit not in audits and audits:
        lines.append(f"No earlier audit here is called {audit}, only {', '.join(audits)}")
    for row in shown:
        lines += ["", f"{row['number']}  {row['severity']}  {row['status']}  {TOLD[row['became']]}", f"  {row['title'][:160]}"]
        for place in row["places"][:upcoming.PLACES]:
            lines += [f"  {place['place']}  {' '.join(place['said'].split())[:200]}", *(f"    {x}" for x in (*present.told(place["today"]), *ruling.told(place["decides"]))), *([f"    The same sentence stands in {', '.join(place['also'])}"] if place["also"] else [])]
        lines += [f"  and {len(row['places']) - upcoming.PLACES} more places"] if len(row["places"]) > upcoming.PLACES else []
        lines.append(f"  {row['id']}")
    lines += ["", f"{left} more, go on with --skip {skip + len(shown)}"] if left else []
    if unmapped:
        lines += ["", f"The import did not say which source holds the documents of {count(unmapped, 'finding')}. Import the same audit again with --map"]
    if every:
        lines += ["", "This compares words and judges nothing. A sentence that is not there any more can be corrected, moved or only put in another way"]
    return Outcome("review earlier", result, lines, completeness="partial" if changed else "complete", diagnostics=changed, suppressed=left)
