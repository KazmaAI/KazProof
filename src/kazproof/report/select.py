"""Narrow a report to what a reader asked for. Whatever is left out is counted, so that nobody takes a part for the whole."""
from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping
from dataclasses import replace
from typing import Any

from ..domain.errors import InvalidInput
from .view import TABLES, Answer, Finding, Open, Place, Report, counted, verify

OF_FINDINGS = {"severity": lambda f: (f.severity,), "owner": lambda f: (f.owner,), "status": lambda f: (f.status,), "since": lambda f: (f.since,) if f.since else ()}
OF_PLACES = {"source": lambda p: (p.spot.source,), "language": lambda p: (p.language,)}
PROPERTIES = (*OF_FINDINGS, "question", *OF_PLACES)
COUNTED = ("findings", "places", "answers", "open")


def kept(report: Report, *, place: Callable[[Place], bool] = lambda _: True, answer: Callable[[Answer], bool] = lambda _: True, finding: Callable[[Finding], bool] = lambda _: True,
         open_: Callable[[Open], bool] = lambda _: True) -> Report:
    """Drop rows together with everything that only they need. References never point to a row that is gone."""
    places = {p.id: p for p in report.places if place(p)}
    answers = {a.id: a for a in report.answers if a.place in places and answer(a)}
    findings = []
    for item in report.findings:
        left = tuple(a for a in item.answers if a in answers)
        if not left or not finding(item):
            continue
        if left != item.answers:
            stand = tuple(dict.fromkeys(answers[a].place for a in left))
            item = replace(item, answers=left, places=stand, questions=tuple(sorted({answers[a].question for a in left})), differences=tuple(d for d in item.differences if d.place in stand))
        findings.append(item)
    # An answer that is no longer current only explains a finding.
    needed = {a for f in findings for a in f.answers}
    answers = {k: a for k, a in answers.items() if a.current or k in needed}
    held = {a.place for a in answers.values()}
    places = {k: p for k, p in places.items() if p.standing != "removed" or k in held}
    opened = tuple(o for o in report.open if (o.place is None or o.place in places) and (o.answer is None or o.answer in answers) and open_(o))
    names = {f.id for f in findings}
    causes = tuple(replace(c, findings=members, correction=replace(c.correction, outstanding=tuple(p for p in c.correction.outstanding if p in places)) if c.correction else None) for c in report.causes if (members := tuple(i for i in c.findings if i in names)))
    left_causes = {c.id for c in causes}
    cited = {e for a in answers.values() for e in a.evidence}
    return replace(report, findings=tuple(f if f.cause is None or f.cause in left_causes else replace(f, cause=None) for f in findings), places=tuple(places.values()), answers=tuple(answers.values()),
                   proofs=tuple(p for p in report.proofs if p.id in cited), open=opened, causes=causes)


def select(report: Report, wanted: Mapping[str, Iterable[str]]) -> Report:
    """`severity`, `owner`, `status` and `since` narrow the findings only, the others the whole report."""
    chosen = {k: found for k, values in wanted.items() if (found := tuple(dict.fromkeys(values)))}
    if unknown := next((k for k in chosen if k not in PROPERTIES), None):
        raise InvalidInput(f"a report cannot be narrowed by {unknown}")
    if not chosen:
        return report
    known = {"source": {s.name for s in report.sources}, "language": {p.language for p in report.places}}
    for name, values in known.items():
        if missing := [x for x in chosen.get(name, ()) if x not in values]:
            raise InvalidInput(f"the report has no {name} {missing[0]}, only {', '.join(sorted(values)) or 'none'}")
    if "since" in chosen and report.since is None:
        raise InvalidInput("there is no earlier state to compare with, name one with --compared-with")

    def fits(rules: Mapping[str, Callable[[Any], tuple[str, ...]]], row: Any) -> bool:
        return all(set(of(row)) & set(chosen[name]) for name, of in rules.items() if name in chosen)
    questions = set(chosen.get("question", ()))
    result = kept(report, place=lambda p: fits(OF_PLACES, p), answer=lambda a: not questions or a.question in questions, finding=lambda f: fits(OF_FINDINGS, f),
                  # What has no language or question may still concern what was asked for.
                  open_=lambda o: (o.place is not None or "source" not in chosen or o.spot.source in chosen["source"]) and (not questions or o.question is None or o.question in questions))
    left = {t: len(getattr(report, t)) - len(getattr(result, t)) for t in TABLES if t in COUNTED}
    return verify(counted(replace(result, selection=chosen, left_out={k: n for k, n in left.items() if n})))
