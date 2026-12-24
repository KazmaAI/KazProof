"""Keep tables in the pages equal to the program or the settings that they describe. Nothing is changed, a patch is a file for a person."""
from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Collection, Iterable, Iterator, Mapping
from pathlib import Path
from typing import Any

from ..domain import records as r
from ..domain.errors import InvalidInput
from ..evidence.reference import Table, table
from ..evidence.view import View
from ..project import Project, Reference, load_project
from ..review import generated, patch
from ..review.edits import LOCAL
from .capture import current_view
from .fixing import save_patches
from .outcome import Outcome, count, shown_at
from .workspace import open_store

PAGES = ("text/markdown", "text/html")
TOLD = {"current": "is current", "outdated": "is outdated", "edited": "was changed by hand", "empty": "has not been written yet", "unavailable": "cannot be made", "unknown": "is not described in the project file",
        "broken": "cannot be read"}
WRITES = ("outdated", "empty")
SHOWN = 40


def _pages(project: Project, views: Mapping[str, View]) -> Iterator[tuple[str, str, View]]:
    """Files that a person writes. A captured site only shows what was built from them."""
    published = {s.rendered for s in project.sites} - {s.source for s in project.sites}
    for source in project.sources:
        if source.kind in LOCAL and source.id not in published:
            for path in views[source.id].entries:
                if views[source.id].media_type(path) in PAGES:
                    yield source.id, path, views[source.id]


def _made(project: Project, spec: Reference, views: Mapping[str, View]) -> tuple[Table | None, str]:
    try:
        return table(views[spec.source], spec, project.internal), ""
    except InvalidInput as error:
        return None, str(error)


def _written(project: Project, spec: Reference, made: Table, region: generated.Region, view: View, path: str) -> tuple[str, tuple[str, ...]]:
    """The new text and its columns. Prose of the product is in one language, so other pages go without it."""
    tag = view.entries[path].language or project.languages[0]
    source = next(s for s in project.sources if s.id == spec.source)
    foreign = tag.casefold().partition("-")[0] != (source.language or project.languages[0]).casefold().partition("-")[0]
    kept = [n for n, c in enumerate(made.columns) if not (foreign and c == "meaning" and spec.show in ("options", "commands"))]
    shown = Table(tuple(made.columns[n] for n in kept), [tuple(row[n] for n in kept) for row in made.rows], made.path, made.paths)
    raw = view.text(path).text
    return generated.written(shown, spec.id, f"{spec.source}/{made.path}", show=spec.show, tag=tag, words=generated.words_for(tag, spec.words), page=view.media_type(path) == "text/html", indent=region.indent,
                             newline="\r\n" if raw[region.start:region.end].count("\r\n") else "\n"), shown.columns


def _places(project: Project, source: str, path: str, view: View, chosen: Mapping[str, Reference], names: Collection[str], tables: Mapping[str, tuple[Table | None, str]]) -> Iterator[tuple[dict[str, Any], generated.Region | None, str]]:
    """What became of every generated table of a page, with its position and the text that it should have."""
    found, wrong = generated.regions(view.document(path))
    common = {"place": f"{source}/{path}", "language": view.entries[path].language}
    for line, reason in wrong:
        yield {**common, "line": line, "reference": None, "state": "broken", "reason": reason, "columns": []}, None, ""
    for region in found:
        row = {**common, "line": region.line, "reference": region.id, "reason": "", "columns": []}
        if region.id not in names:
            yield {**row, "state": "unknown"}, None, ""
        elif region.id in chosen:
            made, reason = tables[region.id]
            text = ""
            if made is not None:
                try:
                    text, columns = _written(project, chosen[region.id], made, region, view, path)
                    row["columns"] = list(columns)
                except InvalidInput as error:
                    reason = str(error)
            old = view.text(path).text[region.start:region.end]
            state = "unavailable" if reason else "current" if generated.same(old, text) else "empty" if region.empty else "edited" if region.edited else "outdated"
            yield {**row, "state": state, "reason": reason}, region, text


def _described(spec: Reference, made: Table | None, reason: str, view: View, places: Iterable[Mapping[str, Any]]) -> dict[str, Any]:
    """Where a table comes from, so that anybody can make it again."""
    return {"id": spec.id, "source": spec.source, "revision": view.manifest.revision, "snapshot": view.snapshot, "command": spec.command, "path": spec.path, "key": spec.key, "show": spec.show, "columns": list(spec.columns), "reason": reason,
            "rows": len(made.rows) if made else 0, "stated_in": made.path if made else None, "files": [{"path": p, "sha256": view.entries[p].blob} for p in made.paths if p in view.entries] if made else [],
            "left_out": [{"name": n, "reason": why} for n, why in made.left_out] if made else [], "places": [p["place"] for p in places if p["reference"] == spec.id]}


def examine(project: Project, views: Mapping[str, View], chosen: Mapping[str, Reference], *, edited: bool = False) -> tuple[dict[str, tuple[Table | None, str]], list[dict[str, Any]], list[dict[str, str]], dict[str, dict[str, tuple[str, str]]]]:
    """The tables themselves, what became of them in the pages, pages that could not be read, and the pages with new tables."""
    known = {x.id: x for x in project.references}
    tables = {n: _made(project, x, views) for n, x in chosen.items()}
    rows: list[dict[str, Any]] = []
    unread: list[dict[str, str]] = []
    changes: dict[str, dict[str, tuple[str, str]]] = defaultdict(dict)
    for source, path, view in _pages(project, views):
        try:
            raw = view.text(path).text
            if generated.NAME not in raw:
                continue
            new, offset = raw, 0
            for row, region, text in _places(project, source, path, view, chosen, known, tables):
                rows.append(row)
                if region is not None and (row["state"] in WRITES or edited and row["state"] == "edited"):
                    new = new[:region.start + offset] + text + new[region.end + offset:]
                    offset += len(text) - (region.end - region.start)
            if new != raw:
                whole = _utf8(view, path)  # with its byte order mark
                changes[source][path] = whole, whole[:len(whole) - len(raw)] + new
        except InvalidInput as error:
            unread.append({"place": f"{source}/{path}", "reason": str(error)})
    return tables, rows, unread, changes


def references(config: Path, names: Collection[str] = (), *, output: Path | None = None, edited: bool = False, state_dir: Path | None = None) -> Outcome:
    project = load_project(config, state_dir=state_dir)
    known = {x.id: x for x in project.references}
    if unknown := [n for n in names if n not in known]:
        raise InvalidInput(f"the project file has no reference {unknown[0]}" + (f", it has {', '.join(known)}" if known else ""))
    if not known:
        raise InvalidInput("the project file has no [[references]], see docs/AUDIT.md")
    chosen = {n: x for n, x in known.items() if not names or n in names}
    with open_store(project) as store:
        views: dict[str, View] = {}
        for source in project.sources:
            if (view := current_view(store, r.named_id("source", source.id))) is None:
                raise InvalidInput(f"{source.id} has no snapshot yet, run kazproof snapshot first")
            views[source.id] = view
        tables, rows, unread, changes = examine(project, views, chosen, edited=edited)
        described = [_described(x, *tables[n], views[x.source], rows) for n, x in chosen.items()]
    patches = {source: patch.make_all(x) for source, x in sorted(changes.items())}
    states = Counter(x["state"] for x in rows)
    unplaced = [x["id"] for x in described if not x["places"]]
    lines = [f"{count(len(described), 'reference')} in {count(len({x['place'] for x in rows if x['reference']}), 'page')}: " + (", ".join(f"{n} {s}" for s, n in sorted(states.items())) or "no table")]
    lines += [f"  {x['place']}:{x['line']}  {x['reference'] or 'A marker'} {TOLD[x['state']]}" + (f", {x['reason']}" if x["reason"] else "") for x in [x for x in rows if x["state"] != "current"][:SHOWN]]
    lines += [f"  {n} stands in no page. Write <!-- kazproof:reference {n} --> and <!-- kazproof:end {n} --> on two lines where it belongs" for n in unplaced]
    lines += [f"  {x['id']} cannot be made, {x['reason']}" for x in described if x["reason"] and x["id"] in unplaced]
    lines += [f"  {x['place']} was not read, {x['reason']}" for x in unread]
    if states["edited"] and not edited:
        lines += ["A table that was changed by hand is left alone. Correct the product, or use --edited to replace it"]
    lines += [line for text in patches.values() for line in ("", *text.rstrip("\n").split("\n"))]
    files: list[str] = []
    if output is not None and patches:
        files = save_patches(project, output, patches, {"references": sorted(chosen)})
        lines += ["", f"Wrote {', '.join(files)} to {shown_at(output)}. Apply a patch in the folder of its source, for example with git apply"]
    gaps = states["unavailable"] or unread or any(x["reason"] for x in described)
    return Outcome("reference", {"references": described, "tables": rows, "unread": unread, "patches": patches}, lines, "findings" if states.total() != states["current"] or unplaced else "ok", "partial" if gaps else "complete",
                   revisions={n: v.manifest.revision for n, v in views.items()}, suppressed=max(0, states.total() - states["current"] - SHOWN), artifacts=files)


def _utf8(view: View, path: str) -> str:
    try:
        return view.data(path).decode("utf-8")
    except UnicodeDecodeError:
        raise InvalidInput("it is not UTF-8, so a patch cannot describe it") from None
