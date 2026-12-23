"""Compare each written page with what a captured site shows for it. Every page is one statement: readers get it as it was written."""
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


def site(config: Path, names: Iterable[str] = (), *, capture: bool = True, state_dir: Path | None = None, actor: str = "operator", clock: Clock = system_clock, permissions: Path | None = None) -> Outcome:
    """Compare the pages now. Decisions and findings come from `audit` and `watch`."""
    project = load_project(config, state_dir=state_dir, permissions=permissions)
    names = list(names)
    known = {s.id: s for s in project.sites}
    if not known:
        raise InvalidInput("the project describes no site, add one with [[sites]]")
    if unknown := [n for n in names if n not in known]:
        raise InvalidInput(f"unknown site {unknown[0]}, configured sites are {', '.join(known)}")
    chosen = [s for s in project.sites if not names or s.id in names]
    found = Table()
    with open_store(project, readonly=False, clock=clock) as store:
        sources = [s for s in project.sources if any(s.id in (x.source, x.rendered) for x in chosen)]
        reports = take(store, project, sources, actor=actor, capture=capture)
        for item in chosen:
            found.add(store, project, item, "as written")
    notes = [{"source": x["source"], **g} for x in reports for g in x["gaps"]] + found.notes
    totals = Counter(x["status"] for x in found.rows)
    groups = grouped(found.rows)
    lines = [", ".join(f"{count(totals[k], 'page')} {k}" for k in ("as written", "different", "not proven") if totals[k]) or "No page was compared."]
    for point, pages, address in groups[:LISTED]:
        more = f" and {count(len(pages) - 1, 'other page')}" if len(pages) > 1 else ""
        lines.append(f"{'open' if point.get('open') else point['severity']}  {pages[0]}{':' + str(point['line']) if point.get('line') else ''}{more}")
        lines.append(f"    {point['told']}{f' ({address}:{line})' if (line := point.get('shown_line')) and not point.get('view') else ''}")
    lines += left_out(found.rows, found.reasons)
    lines += [f"Incomplete: {g['source']} {g['subject']} ({g['reason']}) {g['detail']}".rstrip() for g in notes[:10]]
    hidden = max(0, len(groups) - LISTED)
    if hidden:
        lines.append(f"{hidden} more differences in --json")
    partial = completeness(reports) != "complete" or bool(totals["not proven"]) or any(n["reason"] in ("no_snapshot", "no_address", "no_page") for n in notes)
    return dated(Outcome("site", {"totals": dict(totals), "pages": found.rows, "differences": len(groups)}, lines, "findings" if totals["different"] else "ok", completeness="partial" if partial else "complete",
                         revisions={x["source"]: x["revision"] for x in reports if x["revision"]}, diagnostics=notes, suppressed=hidden), reports)
