"""What is different between two evaluated states: what a change brings, or what came after the last release."""
from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, replace
from typing import Any

from ..domain import records as r
from ..report import change as note, view
from ..report.select import kept
from . import extracting
from .auditing import unopened
from .outcome import count
from .projecting import Frame, Projection

SHOWN = 20
LISTS = ("new", "changed", "settled", "questions")


def _key(item: view.Open) -> tuple[Any, ...]:
    """The same question at two times. A capture has a new name each time."""
    return (item.kind, item.spot.source, item.spot.path, item.detail) if item.kind == "gap" else (item.kind, item.id, item.question, item.detail)


@dataclass(frozen=True)
class Earlier:
    """What has to be remembered of a state to tell later what is different."""

    findings: Mapping[str, tuple[int, str]]  # revision and severity
    questions: frozenset[tuple[Any, ...]]
    complete: bool  # whether every source was read
    unread: int = 0  # documents that nobody had read, or not all of them


def _unread(frame: Frame) -> int:
    partly = {(c.source, c.path) for c in frame.store.heads("coverage", method=extracting.METHOD_COVERAGE) if c.status in ("partial", "inaccessible")}
    return len(partly.union(unopened(frame.store, frame.basis.get("pairs", ()))))


def remembered(frame: Frame) -> Earlier:
    rows = Projection(frame).open_rows()
    return Earlier({f.id: (f.rev, f.severity) for f in frame.store.heads("finding")}, frozenset(map(_key, rows)), not any(x.kind == "gap" for x in rows), _unread(frame))


def different(shown: view.Report, earlier: Earlier) -> view.Report:
    """Only what is not as it was. A statement that is gone waits for one answer and is told once."""
    fresh = kept(shown, finding=lambda f: f.since not in (None, "passed") or f.since is None and f.outstanding and f.revision != earlier.findings.get(f.id, (0, ""))[0], open_=lambda o: _key(o) not in earlier.questions)
    waiting = {o.place for o in fresh.open if o.kind in ("recheck", "rejudge")}
    return replace(fresh, open=tuple(o for o in fresh.open if o.kind != "place" or o.id not in waiting))


def introduced(fresh: view.Report, earlier: Earlier) -> list[view.Finding]:
    """New problems, and old ones that are graver now. What was as wrong before is nobody's news."""
    rank = r.SEVERITIES.index
    return [f for f in fresh.findings if f.since in note.ADDED or f.since is None and f.outstanding and rank(f.severity) < rank(earlier.findings[f.id][1])]


def weighty(fresh: view.Report) -> bool:
    """Whether anything needs attention. A statement without evidence does not, because nothing speaks against it."""
    return any(o.kind not in note.QUIET for o in fresh.open) or any(f.since not in note.SETTLED for f in fresh.findings)


# As data ---------------------------------------------------------------------------------------------------------

def _place(item: view.Place, roots: Mapping[str, str]) -> dict[str, Any]:
    return {"id": item.id, "source": item.spot.source, "file": note.file_of(item.spot, roots), "line": item.spot.start_line, "language": item.language, "text": item.text}


def _findings(shown: view.Report, since: Iterable[str | None], roots: Mapping[str, str]) -> list[dict[str, Any]]:
    places = {p.id: p for p in shown.places}
    return [{"finding": f.id, "since": f.since, "status": f.status, "severity": f.severity, "owner": f.owner, "type": f.type, "title": f.title, "detail": f.detail, "questions": list(f.questions), "cause": f.cause,
             "places": [_place(places[p], roots) for p in f.places]} for f in shown.findings if f.since in since]


def _name(item: view.Open) -> str:
    """What a reader finds in every workspace. Review work and captures belong to the one that they were made in, and that of a check is thrown away."""
    return f"source:{item.spot.source}" if item.kind == "gap" else item.place or item.id if item.kind in ("recheck", "rejudge") else item.id


def wire(whole: view.Report, fresh: view.Report, roots: Mapping[str, str]) -> dict[str, Any]:
    old = [f for f in whole.findings if f.outstanding and f.since is None]
    return {"new": _findings(fresh, note.ADDED, roots), "changed": _findings(fresh, (None,), roots), "settled": _findings(fresh, note.SETTLED, roots), "existing": {s: n for s in r.SEVERITIES if (n := sum(f.severity == s for f in old))},
            "questions": [{"kind": x.kind, "id": _name(x), "source": x.spot.source, "file": note.file_of(x.spot, roots), "line": x.spot.start_line, "text": x.text, "reason": x.reason, "question": x.question} for x in fresh.open]}


def cut(result: Mapping[str, Any], names: Iterable[str], limit: int | None) -> dict[str, Any]:
    """The first entries of each list, and how many there are besides."""
    if limit is None:
        return dict(result)
    return {**result, **{k: result[k][:limit] for k in names}, "more": {k: len(result[k]) - limit for k in names if len(result[k]) > limit}}


# As lines --------------------------------------------------------------------------------------------------------

def total(result: Mapping[str, Any], name: str) -> int:
    return len(result[name]) + result.get("more", {}).get(name, 0)


def _told(rows: list[dict[str, Any]], hides_owners: bool) -> Iterable[str]:
    for row in rows[:SHOWN]:
        yield f"  {row['severity']}  {'' if hides_owners else 'for ' + row['owner'] + '  '}{row['title'][:160]}"
        yield from (f"      {p['file']}{':' + str(p['line']) if p['line'] else ''}  {p['language']}" for p in row["places"][:note.ROWS])
        if len(row["places"]) > note.ROWS:
            yield f"      {len(row['places']) - note.ROWS} more places"
        if row["detail"] and row["detail"] != row["title"]:
            yield f"    {row['detail'][:300]}"
    if len(rows) > SHOWN:
        yield f"  {len(rows) - SHOWN} more in --json"


def lines(result: Mapping[str, Any], hides_owners: bool, settled: str = "No longer wrong") -> list[str]:
    found = [f"New problems: {total(result, 'new')}", *_told(result["new"], hides_owners)]
    if result["changed"]:
        found += [f"Still wrong, in another way: {total(result, 'changed')}", *_told(result["changed"], hides_owners)]
    found += [f"{settled}: {total(result, 'settled')}", *_told(result["settled"], hides_owners)]
    if result["questions"]:
        found += [f"New open questions: {total(result, 'questions')}", *(f"  {x['kind']}  {x['file']}{':' + str(x['line']) if x['line'] else ''}  {x['text'][:100]}  {x['reason'][:160]}".rstrip() for x in result["questions"][:SHOWN])]
    return found


def counts(numbers: Mapping[str, int]) -> str:
    return ", ".join(f"{k} {n}" for k, n in numbers.items()) or "0"


def shortened(result: Mapping[str, Any]) -> list[str]:
    left = sum(result.get("more", {}).values())
    return [f"{count(left, 'more entry', 'more entries')} with a higher --limit"] if left else []
