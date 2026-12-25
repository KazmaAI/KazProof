"""Write reports for people and programs from one projection of the audit state."""
from __future__ import annotations

from collections import Counter
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from contextlib import contextmanager, nullcontext
from dataclasses import replace
from pathlib import Path

from ..domain import records as r
from ..domain.errors import Conflict, InvalidInput, NotPermitted
from ..domain.wire import plain
from ..observe import baseline
from ..project import Project, load_project
from ..report import machine, pages, sarif, view, xlsx
from ..report.fonts import Shelf
from ..report.select import PROPERTIES, select
from ..report.share import share
from ..report.texts import LANGUAGES
from ..storage.folder import replace_all
from ..storage.store import Clock, Store, system_clock
from .auditing import inputs
from .baselines import AUDIT, frozen_states, pick, rank, state_of
from .following import last_evaluation
from .outcome import Outcome, count, shown_at, table
from .projecting import Frame, Projection
from .reader import Quick
from .starting import name_of
from .waiting import each
from .workspace import open_store, outside

__all__ = ["FORMATS", "LANGUAGES", "PROPERTIES", "report"]
FILES = "kazproof.report-files"
FORMATS = ("html", "markdown", "pdf", "xlsx", "json", "jsonl", "csv", "sarif")
WRITERS: dict[str, Callable[[view.Report, Sequence[str], Sequence[Path]], Mapping[str, str | bytes]]] = {
    "html": lambda x, languages, _: pages.stored(x, languages),
    "markdown": lambda x, languages, _: pages.markdown(x, languages),
    "pdf": lambda x, languages, fonts: pages.pdf(x, languages, Shelf(fonts)),
    "xlsx": lambda x, languages, _: {f"report.{language}.xlsx": xlsx.write(x, language) for language in languages},
    "sarif": lambda x, *_: {"report.sarif": sarif.write(x)},
    "json": lambda x, *_: {"report.json": view.encoded(x)},
    "jsonl": lambda x, *_: {"report.jsonl": b"".join(line.encode("utf-8") for line in machine.json_lines(x))},
    "csv": lambda x, *_: {f"{t.name}.csv": machine.csv_text(t) for t in machine.tables(x)},
}


def newest(store: Store, project: Project) -> Frame:
    """The last evaluation. It is no longer the current state once anything changed that it rests on."""
    basis = last_evaluation(store)
    if basis != inputs(store, project, basis["moment"]):
        raise Conflict("sources, statements or rules changed since the last evaluation, run kazproof watch or kazproof audit first")
    if ages := {s.id: s.max_age_days for s in project.sources if s.ages}:
        basis["max_ages"] = ages
    return Frame(store, basis, basis["engine"])


@contextmanager
def frozen(store: Store, item: r.Baseline) -> Iterator[Frame]:
    frozen = baseline.open_manifest(store, item.manifest)
    if wrong := baseline.differences(store, frozen):
        raise Conflict(f"the baseline cannot be shown, {wrong[0]}")
    with baseline.reopen(store, frozen) as past:
        yield Frame(past, frozen.basis, frozen.engine, item, state_of(store, item).created_at, _approval(store, item))


def _approval(store: Store, item: r.Baseline) -> view.Approval | None:
    if item.label == AUDIT:
        return None
    return view.Approval(at=item.created_at, until=item.expires_at, standing=rank(store, item), revoked_at=item.revoked_at, by=item.approved_by, reason=item.reason)


def _earlier(store: Store, shown: r.Baseline | None, wanted: str | None) -> r.Baseline | None:
    """The state to compare with. By default the newest baseline before the one that is shown."""
    if wanted == "none":
        return None
    if wanted is not None:
        return pick(store, wanted)
    known = frozen_states(store)  # An approval must not change what a report is compared with.
    if shown is not None:
        known = known[:next(n for n, x in enumerate(known) if x.manifest == shown.manifest)]
    return known[-1] if known else None


def project_view(store: Store, project: Project, *, folder: str = "", ident: str | None = None, since: str | None = None) -> view.Report:
    """`folder` is the name of the one with the project file, for a project whose ID says nothing to people."""
    shown = pick(store, ident) if ident else None
    older = _earlier(store, shown, since)
    now = Quick(store)  # The present state is asked for the same records again and again, and the window has read most of them for the page before.
    with (frozen(store, shown) if shown else nullcontext(newest(now, project))) as frame, (frozen(store, older) if older else nullcontext(None)) as past:
        found = replace(Projection(frame, past).report(), shown_to=project.shown_to, name=name if (name := name_of(project.project, folder)) != project.project else "")
    now.share()
    return found


def _lines(shown: view.Report) -> list[str]:
    by = lambda name, prop: ", ".join(f"{k} {n}" for k, n in shown.total(name, prop).counts.items())  # noqa: E731
    left = ", ".join(f"{n} {name}" for name, n in shown.left_out.items())
    whose = f"  ({by('outstanding', 'owner')})" if shown.count("outstanding") and not shown.hides("owners") else ""
    rows = [("outstanding findings", f"{shown.count('outstanding')}{whose}"), ("affected places", len({p.id for _, p in view.affected(shown)})),
            *([] if shown.hides("open") else [("open questions", f"{shown.count('open')}  ({by('open', 'kind')})" if shown.count("open") else 0)]), *([(f"since {shown.since.created_at[:10]}", by("changes", "since") or "no change")] if shown.since else []),
            *([("left out", left)] if left else [])]
    head = [f"Prepared for {shown.shared.audience}, without {', '.join(shown.shared.hidden) or 'leaving out any kind of detail'}"] if shown.shared else []
    return [*head, f"State of {shown.moment}" + (f", kept by {shown.baseline.id}" if shown.baseline else ""), *table(rows), *([] if shown.whole else ["The audit is incomplete."])]


def report(config: Path, *, output: Path | None = None, formats: Iterable[str] = (), languages: Iterable[str] = (), selection: Mapping[str, Iterable[str]] | None = None, ident: str | None = None, since: str | None = None,
           audience: str | None = None, fonts: Iterable[Path] = (), permissions: Path | None = None, state_dir: Path | None = None, clock: Clock = system_clock) -> Outcome:
    """Reads the state and changes nothing in it. Without a format and a folder only the summary and the view itself are returned."""
    project = load_project(config, state_dir=state_dir, permissions=permissions)
    if permissions is not None and audience is None:
        raise InvalidInput("a report needs no permission file, except with --for")
    if audience is not None and project.permissions is None:
        raise NotPermitted("a report for others needs a permission file, name it with --permissions")
    chosen = tuple(dict.fromkeys(formats))
    if output is None and (audience is not None or project.shown_to and chosen):
        raise InvalidInput("name the folder for a report for others with --output, so that it never mixes with your own")
    folder, given = outside(project, output or project.reports) if chosen or output else None, tuple(fonts)
    if given and "pdf" not in chosen:
        raise InvalidInput("a font is only used with --format pdf")
    with open_store(project, clock=clock) as store:
        shown = project_view(store, project, folder=config.absolute().parent.name, ident=ident, since=since)
        if audience is not None:
            shown = share(shown, project.permissions.to_share(audience, clock()), [(s.id, s.readers) for s in project.sources])
        shown = select(shown, selection or {})
    lines = _lines(shown)
    if folder is None:
        return Outcome("report", {"report": view.to_wire(shown)}, lines)
    files = {name: content if isinstance(content, bytes) else content.encode("utf-8") for form in each(chosen or FORMATS[:1], "Writing the report") for name, content in WRITERS[form](shown, tuple(dict.fromkeys(languages)) or LANGUAGES[:1], given).items()}
    about = {"project": shown.project, "moment": shown.moment, "complete": shown.complete, **({"waiting": True} if shown.waiting else {}), "baseline": shown.baseline.id if shown.baseline else None, "since": shown.since.id if shown.since else None,
             "audience": shown.shared.audience if shown.shared else None,
             **({"shown_to": list(shown.shown_to)} if shown.shown_to else {}), "selection": {k: list(x) for k, x in shown.selection.items()}, "release": shown.release, "view": view.checksum(shown)}
    manifest = replace_all(folder, FILES, files, about)
    lines += ["", f"Wrote {count(len(files), 'file')} to {shown_at(folder)}", *(f"  {name}" for name in manifest["files"])]
    missing = {"left_out": plain(shown.left_out), "hidden": list(shown.shared.hidden) if shown.shared else [], "not_read": dict(Counter(x.detail or x.kind for x in shown.open if x.kind in ("gap", "unread")))}
    return Outcome("report", {"folder": folder.name, "manifest": manifest, "totals": plain(shown.totals), **missing}, lines, artifacts=[*manifest["files"]])
