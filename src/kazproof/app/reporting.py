"""Write reports for people and programs from one projection of the audit state."""
from __future__ import annotations

from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from contextlib import contextmanager, nullcontext
from pathlib import Path

from ..domain import records as r
from ..domain.errors import Conflict, InvalidInput, NotPermitted
from ..domain.wire import canonical, digest_bytes
from ..observe import baseline
from ..project import Project, load_project
from ..report import machine, pages, sarif, view, xlsx
from ..report.fonts import Shelf
from ..report.select import PROPERTIES, select
from ..report.share import share
from ..report.texts import LANGUAGES
from ..storage.folder import replace_all
from ..storage.store import Clock, Store, system_clock
from .auditing import evaluated, inputs
from .baselines import pick
from .outcome import Outcome, count, table
from .projecting import Frame, Projection
from .workspace import open_store

__all__ = ["FORMATS", "LANGUAGES", "PROPERTIES", "report"]
FILES = "kazproof.report-files"
FORMATS = ("html", "markdown", "pdf", "xlsx", "json", "jsonl", "csv", "sarif")
WRITERS: dict[str, Callable[[view.Report, Sequence[str], Sequence[Path]], Mapping[str, str | bytes]]] = {
    "html": lambda x, languages, _: pages.html(x, languages),
    "markdown": lambda x, languages, _: pages.markdown(x, languages),
    "pdf": lambda x, languages, fonts: pages.pdf(x, languages, Shelf(fonts)),
    "xlsx": lambda x, languages, _: {f"report.{language}.xlsx": xlsx.write(x, language) for language in languages},
    "sarif": lambda x, *_: {"report.sarif": sarif.write(x)},
    "json": lambda x, *_: {"report.json": view.dumps(x)},
    "jsonl": lambda x, *_: {"report.jsonl": "".join(machine.json_lines(x))},
    "csv": lambda x, *_: {f"{t.name}.csv": machine.csv_text(t) for t in machine.tables(x)},
}


def _newest(store: Store, project: Project) -> Frame:
    """The last evaluation. It is no longer the current state once anything changed that it rests on."""
    basis = evaluated(store)
    if basis is None:
        raise InvalidInput("nothing was evaluated yet, run kazproof audit first")
    if basis != inputs(store, project, basis["moment"]):
        raise Conflict("sources, statements or rules changed since the last evaluation, run kazproof watch or kazproof audit first")
    if ages := {s.id: s.max_age_days for s in project.sources if s.kind == "live"}:
        basis["max_ages"] = ages
    return Frame(store, basis, basis["engine"])


@contextmanager
def _frozen(store: Store, item: r.Baseline) -> Iterator[Frame]:
    frozen = baseline.open_manifest(store, item.manifest)
    if wrong := baseline.differences(store, frozen):
        raise Conflict(f"the baseline cannot be shown, {wrong[0]}")
    with baseline.reopen(store, frozen) as past:
        yield Frame(past, frozen.basis, frozen.engine, item)


def _earlier(store: Store, shown: r.Baseline | None, wanted: str | None) -> r.Baseline | None:
    """The state to compare with. By default the newest baseline before the one that is shown."""
    if wanted == "none":
        return None
    if wanted is not None:
        return pick(store, wanted)
    known = store.recorded("baseline")
    found = map(store.get, reversed(known[:known.index(shown.id)] if shown else known))
    return next((x for x in found if shown is None or x.manifest != shown.manifest), None)  # The same state can be kept twice, the second time as approved.


def project_view(store: Store, project: Project, *, ident: str | None = None, since: str | None = None) -> view.Report:
    shown = pick(store, ident) if ident else None
    older = _earlier(store, shown, since)
    with (_frozen(store, shown) if shown else nullcontext(_newest(store, project))) as frame, (_frozen(store, older) if older else nullcontext(None)) as past:
        return Projection(frame, past).report()


def _target(project: Project, output: Path | None) -> Path:
    """A folder outside of everything that is read or that holds the state."""
    folder = (output or project.reports).absolute().resolve()
    if folder.is_file():
        raise InvalidInput(f"{folder.name} is a file, name a folder")
    for name, root in [("the state", project.state), *((f"the source {s.id}", s.root) for s in project.sources if s.kind in ("files", "html"))]:
        root = root.resolve()
        if folder == root or folder.is_relative_to(root) or root.is_relative_to(folder):
            raise InvalidInput(f"reports cannot be written there, the folder overlaps with {name}")
    return folder


def _lines(shown: view.Report) -> list[str]:
    by = lambda name, prop: ", ".join(f"{k} {n}" for k, n in shown.total(name, prop).counts.items())  # noqa: E731
    left = ", ".join(f"{n} {name}" for name, n in shown.left_out.items())
    whose = f"  ({by('outstanding', 'owner')})" if shown.count("outstanding") and not shown.hides("owners") else ""
    rows = [("outstanding findings", f"{shown.count('outstanding')}{whose}"), ("affected places", len({p.id for _, p in view.affected(shown)})),
            *([] if shown.hides("open") else [("open questions", f"{shown.count('open')}  ({by('open', 'kind')})" if shown.count("open") else 0)]), *([(f"since {shown.since.created_at[:10]}", by("changes", "since") or "no change")] if shown.since else []),
            *([("left out", left)] if left else [])]
    head = [f"Prepared for {shown.shared.audience}, without {', '.join(shown.shared.hidden) or 'leaving out any kind of detail'}"] if shown.shared else []
    return [*head, f"State of {shown.moment}" + (f", kept by {shown.baseline.id}" if shown.baseline else ""), *table(rows), *([] if shown.complete else ["The audit is incomplete."])]


def report(config: Path, *, output: Path | None = None, formats: Iterable[str] = (), languages: Iterable[str] = (), selection: Mapping[str, Iterable[str]] | None = None, ident: str | None = None, since: str | None = None,
           audience: str | None = None, fonts: Iterable[Path] = (), permissions: Path | None = None, state_dir: Path | None = None, clock: Clock = system_clock) -> Outcome:
    """Reads the state and changes nothing in it. Without a format and a folder only the summary and the view itself are returned."""
    project = load_project(config, state_dir=state_dir, permissions=permissions)
    if permissions is not None and audience is None:
        raise InvalidInput("a report needs no permission file, except with --for")
    if audience is not None and project.permissions is None:
        raise NotPermitted("a report for others needs a permission file, name it with --permissions")
    if audience is not None and output is None:
        raise InvalidInput("name the folder for a report for others with --output, so that it never mixes with your own")
    chosen = tuple(dict.fromkeys(formats))
    folder, given = _target(project, output) if chosen or output else None, tuple(fonts)
    if given and "pdf" not in chosen:
        raise InvalidInput("a font is only used with --format pdf")
    with open_store(project, clock=clock) as store:
        shown = project_view(store, project, ident=ident, since=since)
        if audience is not None:
            shown = share(shown, project.permissions.to_share(audience, clock()), [(s.id, s.readers) for s in project.sources])
        shown = select(shown, selection or {})
    lines, wire = _lines(shown), view.to_wire(shown)
    if folder is None:
        return Outcome("report", {"report": wire}, lines)
    files = {name: content if isinstance(content, bytes) else content.encode("utf-8") for form in chosen or FORMATS[:1] for name, content in WRITERS[form](shown, tuple(dict.fromkeys(languages)) or LANGUAGES[:1], given).items()}
    about = {"project": shown.project, "moment": shown.moment, "complete": shown.complete, "baseline": shown.baseline.id if shown.baseline else None, "since": shown.since.id if shown.since else None,
             "audience": shown.shared.audience if shown.shared else None,
             "selection": {k: list(x) for k, x in shown.selection.items()}, "release": shown.release, "view": digest_bytes(canonical(wire).encode("utf-8"))}
    manifest = replace_all(folder, FILES, files, about)
    lines += ["", f"Wrote {count(len(files), 'file')} to {folder.name}", *(f"  {name}" for name in manifest["files"])]
    return Outcome("report", {"folder": folder.name, "manifest": manifest, "totals": wire["totals"]}, lines, artifacts=[*manifest["files"]])
