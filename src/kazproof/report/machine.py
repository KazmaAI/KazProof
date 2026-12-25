"""JSON, JSON lines and flat tables for other programs."""
from __future__ import annotations

from collections.abc import Iterable, Iterator, Sequence
import csv
from dataclasses import dataclass, replace
import io
import json
import re
from typing import Any

from ..domain.wire import plain
from .document import Later, visible
from .view import FORMAT, SCHEMA, TABLES, Answer, Finding, Place, Report, Today, Value, affected, scope_text, to_wire

ROWS = {"sources": "source", "findings": "finding", "places": "place", "answers": "answer", "proofs": "proof", "open": "open", "causes": "cause"}
# Spreadsheet programs run a cell that starts like this. Some skip spaces first, and some accept the wide forms.
_ENDS = {x: f"\\u{x:04x}" for x in (0x85, 0x2028, 0x2029)}  # Some programs end a line at these as well.
ACTIVE = re.compile(r"\s*'*[=+\-@\t\r\n＝＋－＠]")


def _compact(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":")).translate(_ENDS)


def json_lines(report: Report) -> Iterator[str]:
    """One object per line. The first describes the report, and the last tells how many came before it, so a cut file is noticed."""
    head = {k: x for k, x in to_wire(replace(report, **{k: () for k in TABLES})).items() if k not in TABLES}
    yield _compact({"row": "report", **head}) + "\n"
    number = 1
    for table, name in ROWS.items():
        for row in getattr(report, table):
            yield _compact({"row": name, **plain(row)}) + "\n"
            number += 1
    yield _compact({"row": "end", "format": FORMAT, "schema": SCHEMA, "rows": number}) + "\n"


@dataclass(frozen=True)
class Table:
    name: str
    columns: tuple[str, ...]
    rows: Sequence[tuple[str | int | None, ...]]


def told(value: Value | None) -> str:
    return "" if value is None else f"{value.value} {value.unit}".strip() if value.unit else value.value


def _place(item: Place) -> tuple[str | int | None, ...]:
    return item.spot.source, item.spot.path, item.spot.start_line, item.spot.inside, item.language, item.edition or "", item.state, scope_text(item.scope)


def _today(item: Place) -> tuple[str, str]:
    """What the page says now, only if it does not have the statement any more."""
    return (item.today.became, _alike(item.today)) if item.today else ("", "")


def _alike(now: Today) -> str:
    """A cell cannot say that a sentence is not like the old one, so it holds only one that is."""
    return now.text if now.near else ""


def _earlier(item: Finding, place: Place) -> tuple[str, str, str]:
    """The sentence that an earlier audit had read, what became of it, and what stands there now."""
    found = next((x for x in item.earlier if x.place == place.id), None)
    return (found.said, found.now.became, _alike(found.now)) if found else ("", *_today(place))


PLACE = ("source", "path", "line", "position", "language", "edition", "state", "scope")


def tables(report: Report) -> Iterator[Table]:
    """The rows of the view without nesting. One line of `findings` is one finding at one place."""
    places, answers, proofs = {p.id: p for p in report.places}, {a.id: a for a in report.answers}, {p.id: p for p in report.proofs}

    def seen(items: Iterable[Answer]) -> tuple[str, str, str]:
        found = [proofs[e] for a in items for e in a.evidence]
        return "\n".join(dict.fromkeys(p.spot.label() for p in found)), "\n".join(dict.fromkeys(told(p.observed) for p in found if p.observed)), "\n".join(dict.fromkeys(p.id for p in found))
    lines: list[tuple[str | int | None, ...]] = []
    words = {(c.id, x.place): (x.before, x.after) for c in report.causes if c.correction for x in c.correction.words}
    for item in report.findings:
        for ident in item.places:
            place, mine = places[ident], [answers[a] for a in item.answers if answers[a].place == ident]
            where, observed, cited = seen(mine)
            other = [d for d in item.differences if d.place == ident]
            stated = "\n".join(d.written for d in other if d.written) or told(place.stated)
            shown = "\n".join(d.shown for d in other if d.shown) if other else observed
            lines.append((item.id, item.status, item.severity, item.owner, item.type, ", ".join(sorted({a.question for a in mine})), item.title, place.text, *_place(place), stated, shown, item.detail,
                          item.impact, item.fix, item.reason, item.cause or "", item.since or "", where, len(item.places), place.id, "\n".join(a.id for a in mine), cited, *words.get((item.cause, ident), ("", "")), item.origin or "", item.audit or "", *_earlier(item, place), "none" if report.doubted(item) else item.judged))
    yield Table("findings", ("finding", "status", "severity", "owner", "type", "question", "title", "statement", *PLACE, "stated", "observed", "detail", "impact", "fix", "reason", "cause", "since",
                             "evidence", "places", "place", "answers", "evidence_ids", "words_before", "words_after", "number", "audit", "earlier_statement", "became", "today", "judged_by"), tuple(lines))  # `none`: rules found it, and nobody judged it yet
    by_place: dict[str, list[Answer]] = {}
    for answer in report.answers:
        if answer.current:
            by_place.setdefault(answer.place, []).append(answer)

    def statement(item: tuple[Place, Answer | None]) -> tuple[str | int | None, ...]:
        place, answer = item
        where, observed, cited = seen([answer] if answer else [])
        return (place.id, place.kind, place.text, *_place(place), told(place.stated), place.standing, place.found, *((answer.question, answer.verdict, answer.before or "", answer.basis, answer.reason,
                answer.actor, answer.decided_at or "") if answer else ("",) * 7), observed, where, answer.id if answer else "", cited, *_today(place))
    yield Table("statements", ("place", "kind", "statement", *PLACE, "stated", "standing", "found", "question", "verdict", "before", "basis", "reason", "actor", "decided_at", "observed", "evidence",
                               "answer", "evidence_ids", "became", "today"), Later([(p, a) for p in report.places if p.standing != "removed" for a in by_place.get(p.id) or (None,)], statement))
    yield Table("evidence", ("evidence", "source", "path", "line", "position", "status", "observed", "excerpt", "limits", "snapshot"),
                tuple((p.id, p.spot.source, p.spot.path, p.spot.start_line, p.spot.inside, p.status, told(p.observed), p.excerpt, "\n".join(p.limitations), p.snapshot) for p in report.proofs))
    known = {f.id: f for f in report.findings}
    yield Table("causes", ("cause", "status", "owner", "title", "mechanism", "fix", "since", "findings", "places", "correction", "summary", "editor", "approved_by", "verifier", "reason", "outstanding", "finding_ids"),
                tuple((c.id, c.status, c.owner, c.title, c.mechanism, c.remedy, c.since or "", len(c.findings), len({p for i in c.findings for p in known[i].places}),
                       *((d.status, d.summary, d.editor, d.approved_by, d.verifier, d.reason, "\n".join(places[p].spot.label() for p in d.outstanding)) if (d := c.correction) else ("",) * 7), "\n".join(c.findings)) for c in report.causes))
    yield Table("open", ("kind", "source", "path", "line", "position", "question", "text", "reason", "detail", "id", "place", "answer"),
                Later(report.open, lambda o: (o.kind, o.spot.source, o.spot.path, o.spot.start_line, o.spot.inside, o.question or "", o.text, o.reason, o.detail, o.id, o.place or "", o.answer or "")))
    yield Table("sources", ("source", "role", "kind", "owner", "approval", "languages", "scope", "revision", "captured_at", "completeness", "files", "snapshot"),
                tuple((s.name, s.role, s.kind, s.owner or "", s.approval, ", ".join(s.languages), scope_text(s.scope), s.revision or "", s.captured_at or "", s.completeness, s.files, s.snapshot or "")
                      for s in report.sources))
    yield Table("totals", ("table", "by", "value", "count", "total"), tuple((t.table, t.by, value, number, t.total) for t in report.totals for value, number in t.counts.items()))


def guarded(value: str | int | None) -> str | int:
    """A text that a spreadsheet would run gets an apostrophe in front, which such programs take as a sign for text."""
    if value is None:
        return ""
    if isinstance(value, int):
        return value
    text = visible(value)
    return f"'{text}" if ACTIVE.match(text) else text


def plain_cell(text: str) -> str:
    """Undo `guarded`."""
    return text[1:] if text.startswith("'") and ACTIVE.match(text[1:]) else text


def csv_text(table: Table) -> str:
    """UTF-8 with a mark at the start, without which Excel misreads Arabic."""
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\r\n")
    writer.writerow(table.columns)
    writer.writerows([guarded(x) for x in row] for row in table.rows)
    return "\ufeff" + out.getvalue()


def distinct(table: Table, column: str) -> set[str | int | None]:
    at = table.columns.index(column)
    return {row[at] for row in table.rows}


__all__ = ["Table", "affected", "csv_text", "distinct", "guarded", "json_lines", "plain_cell", "tables", "visible"]
