"""Compare each page and each program catalog with its version in another language."""
from __future__ import annotations

from collections import Counter
from collections.abc import Iterable
from pathlib import Path
from typing import Any

from ..domain import records as r
from ..domain.errors import InvalidInput
from ..evidence.points import point_from
from ..project import load_project
from ..sources.translations import Translation
from ..storage.store import Clock, Store, system_clock
from . import settling
from .capture import completeness, dated, take
from .outcome import Outcome, count, unread_line
from .pairing import Table, grouped, left_out
from .workspace import open_store

LISTED = 60


def _weighed(store: Store, specs: Iterable[Translation], rows: list[dict[str, Any]]) -> None:
    """Say beside a difference which page fits the document that decides, as far as the documents were compared before."""
    by = {x.id: x for x in specs}
    for row in rows:
        spec, page = by[row["translation"]], row["page"]
        original, path = (spec.source, row["address"]), (spec.versions, page.removeprefix(f"{spec.versions}/"))
        for point in row["points"]:
            found = None if point.get("open") else settling.weigh(store, *((r.named_id("source", s), p) for s, p in (original, path)), [point_from(point)])
            if found and (told := settling.sentence(found, "/".join(original), page)):
                point["settles"] = told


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
        _weighed(store, chosen, found.rows)
    notes = [{"source": x["source"], **g} for x in reports for g in x["gaps"]] + found.notes
    totals = Counter(x["status"] for x in found.rows)
    groups = grouped(found.rows)
    lines = [", ".join(f"{count(totals[k], 'version')} {told}" for k, told in (("translated", "translated"), ("different", "different"), ("not proven", "not proven")) if totals[k]) or "No version was compared."]
    for point, pages, original in groups[:LISTED]:
        more = f" and {count(len(pages) - 1, 'other version')}" if len(pages) > 1 else ""
        lines.append(f"{'open' if point.get('open') else point['severity']}  {pages[0]}{':' + str(point['shown_line']) if point.get('shown_line') else ''}{more}")
        lines.append(f"    {point['told']}{f' ({original}:{line})' if (line := point.get('line')) else ''}")
        lines += [f"    {point['settles']}"] if point.get("settles") else []
    lines += left_out(found.rows, found.reasons)
    lines += [unread_line(g) for g in notes[:10]]
    hidden = max(0, len(groups) - LISTED)
    if hidden:
        lines.append(f"{hidden} more differences in --json")
    partial = completeness(reports) != "complete" or bool(totals["not proven"]) or any(n["reason"] in ("no_snapshot", "no_page", "no_catalog") for n in notes)
    return dated(Outcome("translations", {"totals": dict(totals), "versions": found.rows, "differences": len(groups)}, lines, "findings" if totals["different"] else "ok", completeness="partial" if partial else "complete",
                         revisions={x["source"]: x["revision"] for x in reports if x["revision"]}, diagnostics=notes, suppressed=hidden), reports)
