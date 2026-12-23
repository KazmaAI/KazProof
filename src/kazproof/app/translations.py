"""Compare each page and each program catalog with its version in another language."""
from __future__ import annotations

from collections import Counter
from collections.abc import Iterable
from pathlib import Path

from ..domain.errors import InvalidInput
from ..project import load_project
from ..storage.store import Clock, system_clock
from .capture import completeness, dated, take
from .outcome import Outcome, count
from .pairing import Table, grouped, left_out
from .workspace import open_store

LISTED = 60


def translations(config: Path, names: Iterable[str] = (), *, languages: Iterable[str] = (), capture: bool = True, state_dir: Path | None = None, actor: str = "operator", clock: Clock = system_clock, permissions: Path | None = None) -> Outcome:
    """Compare the versions now. Decisions and findings come from `audit` and `watch`."""
    project = load_project(config, state_dir=state_dir, permissions=permissions)
    names, languages = list(names), list(languages)
    known = {x.id: x for x in project.translations}
    if not known:
        raise InvalidInput("the project describes no translation, add one with [[translations]]")
    if unknown := [n for n in names if n not in known]:
        raise InvalidInput(f"unknown translation {unknown[0]}, configured translations are {', '.join(known)}")
    chosen = [x for x in project.translations if not names or x.id in names]
    if unknown := [x for x in languages if not any(x in t.languages for t in chosen)]:
        raise InvalidInput(f"no translation into {unknown[0]}, the project has {', '.join(dict.fromkeys(x for t in chosen for x in t.languages))}")
    found = Table()
    with open_store(project, readonly=False, clock=clock) as store:
        needed = {n for x in chosen for n in (x.source, x.versions, *(y.source for y in x.labels))}
        reports = take(store, project, [s for s in project.sources if s.id in needed], actor=actor, capture=capture)
        for item in chosen:
            found.add(store, project, item, "translated", (lambda pair: pair.language in languages) if languages else None)
    notes = [{"source": x["source"], **g} for x in reports for g in x["gaps"]] + found.notes
    totals = Counter(x["status"] for x in found.rows)
    groups = grouped(found.rows)
    lines = [", ".join(f"{count(totals[k], 'version')} {told}" for k, told in (("translated", "translated"), ("different", "different"), ("not proven", "not proven")) if totals[k]) or "No version was compared."]
    for point, pages, original in groups[:LISTED]:
        more = f" and {count(len(pages) - 1, 'other version')}" if len(pages) > 1 else ""
        lines.append(f"{'open' if point.get('open') else point['severity']}  {pages[0]}{':' + str(point['shown_line']) if point.get('shown_line') else ''}{more}")
        lines.append(f"    {point['told']}{f' ({original}:{line})' if (line := point.get('line')) else ''}")
    lines += left_out(found.rows, found.reasons)
    lines += [f"Incomplete: {g['source']} {g['subject']} ({g['reason']}) {g['detail']}".rstrip() for g in notes[:10]]
    hidden = max(0, len(groups) - LISTED)
    if hidden:
        lines.append(f"{hidden} more differences in --json")
    partial = completeness(reports) != "complete" or bool(totals["not proven"]) or any(n["reason"] in ("no_snapshot", "no_page", "no_catalog") for n in notes)
    return dated(Outcome("translations", {"totals": dict(totals), "versions": found.rows, "differences": len(groups)}, lines, "findings" if totals["different"] else "ok", completeness="partial" if partial else "complete",
                         revisions={x["source"]: x["revision"] for x in reports if x["revision"]}, diagnostics=notes, suppressed=hidden), reports)
