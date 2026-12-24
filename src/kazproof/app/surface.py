"""Compare the public names of the product with the statements that readers see. A name without any is a gap, even if every sentence is right."""
from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field, replace
from pathlib import Path
import re
from typing import Any

from ..domain import records as r
from ..domain.errors import InvalidInput
from ..domain.wire import digest, plain
from ..evidence.inventory import VERSION, Catalog, Mentions, excused, programs, registry
from ..evidence.interface import VERSION as INTERFACE
from ..evidence.links import PAIRED
from ..evidence.view import Unreadable, View
from ..observe import affected
from ..project import Project, load_project
from ..storage.store import Clock, Store, system_clock
from . import extracting, linking
from .capture import completeness, current_view, dated, latest_snapshot, take
from .outcome import Outcome, count, unread_line
from .workspace import open_store

METHOD = "inventory"
GAP, SEEN = "undocumented", ("documented", "example", "elsewhere")
STATES = (GAP, "example", "elsewhere", "documented", "internal", "hidden")
TOLD = {GAP: "in no statement", "example": "only used in examples", "elsewhere": "described for another command only", "documented": "documented", "internal": "internal",
        "hidden": "not shown by the product itself"}
SHOWN = 40
_WORD = re.compile(r"(?<![\w-])--?[\w][\w-]*|<[\w-]+>|[\w.-]*\w")


@dataclass
class Surface:
    """`rows` holds one entry for each public name, or nothing if nobody asked for the pages to be read."""

    catalogs: list[dict[str, Any]] = field(default_factory=list)
    rows: list[dict[str, Any]] = field(default_factory=list)
    notes: list[dict[str, str]] = field(default_factory=list)

    @property
    def undocumented(self) -> list[str]:
        return [f"{x['source']}: {x['name']}" for x in self.rows if x["status"] == GAP]


def _readers(store: Store, project: Project) -> list[str]:
    """Sources with pages for readers. A policy demands something and describes nothing."""
    read = set(extracting.extracted(store))
    return [i for s in project.sources if s.role in ("publication", "translation") and (i := r.named_id("source", s.id)) in read]


def _statements(store: Store, pages: Iterable[str]) -> dict[str, list[r.Occurrence]]:
    """Places where readers see a statement now, by claim."""
    found: dict[str, list[r.Occurrence]] = defaultdict(list)
    for name in pages:
        for item in store.referrers(name, kind="occurrence", role="source"):
            if item.state == "current" and item.status == "resolved" and item.method not in PAIRED:
                found[r.split_ref(item.claim)[0]].append(item)
    return found


def _bare(text: str, name: str) -> bool:
    """An entry of a list or a link that repeats the name and says nothing about it."""
    return text.strip(" .:`") in (name, name.partition(" ")[2], name.split(" ")[-1])


def _linked(store: Store, face: Any, source: str, claims: Iterable[str]) -> dict[str, tuple[set[str], set[str]]]:
    """Claims that describe a name of the program, and claims that only use it in an example."""
    found: dict[str, tuple[set[str], set[str]]] = defaultdict(lambda: (set(), set()))
    known, seen = set(claims), {}
    for binding in store.heads("binding"):
        if binding.role == "none" or binding.question != linking.QUESTION or binding.claim not in known:
            continue
        if binding.selector not in seen:
            selector = store.get(binding.selector)
            seen[binding.selector] = (selector.form, face.about(selector.form, selector.key)) if selector.source == source and selector.form in ("interface", "invocation") else ("", [])
        form, names = seen[binding.selector]
        for name in names:
            if form == "invocation" or not _bare(store.get(binding.claim).text, name):
                found[name][form == "invocation"].add(binding.claim)
    return found


def _named(store: Store, catalog: Catalog, claims: Iterable[str]) -> dict[str, tuple[set[str], set[str]]]:
    """Statements that contain a name of a registry or stand under a heading that does."""
    found: dict[str, tuple[set[str], set[str]]] = defaultdict(lambda: (set(), set()))
    mentions = Mentions(catalog)
    for ident in claims:
        claim = store.get(ident)
        if claim.disposition != "narrative":
            for name in mentions.of(claim.text, *claim.context):
                if not _bare(claim.text, name):
                    found[name][claim.disposition == "example"].add(ident)
    return found


def _rows(project: Project, source: str, catalog: Catalog, about: dict[str, tuple[set[str], set[str]]], places: dict[str, list[r.Occurrence]]) -> list[dict[str, Any]]:
    rows, by_place = [], defaultdict(list)
    for item in catalog.items:
        described, used = about.get(item.name, (set(), set()))
        told = sorted({o.id for c in described for o in places[c]})
        shown = sorted({o.id for c in used - described for o in places[c]})
        languages = sorted({o.language for c in described | used for o in places[c]})
        excuse = excused(project.internal, item.name)
        status = "internal" if excuse else "hidden" if item.hidden else "documented" if told else "example" if shown else GAP
        row = {"name": item.name, "kind": item.kind, "status": status, "source": source, "path": item.path, "line": item.line, "languages": languages, "statements": told, "examples": shown,
               "reason": excuse.reason if excuse else item.hidden}
        rows.append(row)
        by_place[item.path, item.line, item.name.split(" ")[-1]].append(row)
    for row in rows:
        if row["status"] == GAP and row["kind"] in ("option", "argument"):  # Several commands can share one declaration.
            other = next((x for x in by_place[row["path"], row["line"], row["name"].split(" ")[-1]] if x["status"] == "documented"), None)
            if other:
                row.update(status="elsewhere", reason=f"described for {other['name'].rpartition(' ')[0]}")
    return rows


def survey(store: Store, project: Project) -> Surface:
    """Read-only. Uses the newest snapshots and the statements and links that are recorded now."""
    result = Surface()
    pages = _readers(store, project)
    if not pages:
        return result
    places = _statements(store, pages)
    views = {s.id: view for s in project.sources if (view := current_view(store, r.named_id("source", s.id))) is not None and (s.role == linking.QUESTION or any(x.source == s.id for x in project.registries))}
    known: set[str] = set()
    for source in project.sources:
        if source.id not in views:
            for spec in project.registries:
                if spec.source == source.id:
                    result.notes.append({"source": source.id, "subject": f"registry {spec.id}", "reason": "no_snapshot", "detail": "nothing was captured from its source"})
            continue
        view = views[source.id]
        found = [(c, _linked(store, view.interface(), view.source, places)) for c in programs(view.interface())] if source.role == linking.QUESTION else []
        found += [(c, _named(store, c, places)) for spec in project.registries if spec.source == source.id for c in (registry(view, spec),)]
        for catalog, about in found:
            rows = _rows(project, source.id, catalog, about, places)
            known.update(x["name"] for x in rows)
            spoken = sorted({t for x in rows for t in x["languages"]})
            missing = {t: [x["name"] for x in rows if x["status"] == "documented" and t not in x["languages"]] for t in spoken}
            result.rows += rows
            result.catalogs.append({"name": catalog.name, "kind": catalog.kind, "source": source.id, "path": catalog.path, "languages": spoken, "totals": dict(Counter(x["status"] for x in rows)),
                                    "missing": {t: v for t, v in missing.items() if v}, "unread": [{"subject": s, "detail": d} for s, d in catalog.unread]})
    unread = any(c["unread"] for c in result.catalogs)
    for item in project.internal:
        idle = [n for n in item.names if not any(excused([replace(item, names=(n,))], k) for k in known)]
        if idle and not unread and not project.shown_to:  # Whoever may not read everything is not told what else there could be.
            result.notes.append({"source": "", "subject": f"internal {item.id}", "reason": "names_nothing", "detail": f"the product has no {', '.join(idle)}"})
    return result


def _record(project: Project, surface: Surface, item: dict[str, Any]) -> r.Coverage:
    rows = [x for x in surface.rows if x["source"] == item["source"] and (x["name"] == item["name"] or x["name"].startswith(item["name"] + " "))]
    names = {s: [x["name"] for x in rows if x["status"] == s] for s in STATES}
    return r.Coverage(id=r.make_id("coverage", METHOD, item["source"], item["name"]), rev=1, project=project.project, source=r.named_id("source", item["source"]), path=item["path"], method=METHOD,
                      status="partial" if names[GAP] or item["unread"] else "checked", completed=tuple(names["documented"]),
                      excluded=tuple(r.Gap(subject=x["name"], reason=x["status"], detail=x["reason"]) for x in rows if x["status"] in ("internal", "hidden")),
                      inaccessible=tuple(r.Gap(subject=x["subject"], reason="unread", detail=x["detail"]) for x in item["unread"]),
                      extra={"name": item["name"], "kind": item["kind"], "languages": item["languages"], "missing": item["missing"], **{s: names[s] for s in (GAP, "example", "elsewhere") if names[s]}})


def recorded(store: Store) -> list[r.Coverage]:
    return [c for c in store.heads("coverage", method=METHOD) if c.status != "not_inspected"]


def _basis(store: Store, project: Project) -> dict[str, Any]:
    sources = [s.id for s in project.sources if s.role == linking.QUESTION or any(x.source == s.id for x in project.registries)]
    return {"version": f"{VERSION}.{INTERFACE}", "snapshots": {s: found.id if (found := latest_snapshot(store, r.named_id("source", s))) else None for s in sources},
            "scope": digest([plain(project.registries), plain(project.internal), _readers(store, project)]),
            "statements": store.last_change(("claim", "occurrence", "binding"), ignoring=affected.EVALUATION), "withheld": store.mark}


def refresh(store: Store, project: Project, *, actor: str) -> Surface | None:
    """Record the coverage of each program and registry. Without a change nothing is read, and nothing is returned."""
    basis = _basis(store, project)
    last = next((x for x in reversed(store.runs()) if x.operation == METHOD and x.status == "completed"), None)
    known = {c.id: c for c in recorded(store)}
    if last is not None and all(plain(last.stats.get(k)) == v for k, v in basis.items()) or not known and not _readers(store, project):
        return None
    run = store.start_run(METHOD, digest(basis), owner=actor)
    surface = survey(store, project)
    records = [_record(project, surface, item) for item in surface.catalogs]
    gone = [replace(c, status="not_inspected") for i, c in known.items() if i not in {x.id for x in records}]
    with store.change(METHOD, actor=actor, reason="Compared public names with the documents") as change:
        for record in [*records, *gone]:
            change.save(record)
    run.finish("completed", {**basis, "notes": surface.notes})
    return surface


def gaps(store: Store) -> list[str]:
    """Public names that no statement describes, as recorded last."""
    return [f"{c.source.partition(':')[2]}: {n}" for c in recorded(store) for n in (c.extra or {}).get(GAP, ())]


def reported(store: Store) -> list[str] | None:
    """What the newest complete evaluation already told, or None if it told nothing about public names."""
    run = next((x for x in reversed(store.runs()) if x.status == "completed" and x.operation in ("audit", "watch")), None)
    return list(run.stats[GAP]) if run is not None and GAP in (run.stats or {}) else None


def _mentioned(store: Store, pages: Iterable[str], names: list[str]) -> dict[str, list[str]]:
    """Places in a page that contain a name although no statement is about it, such as a summary of the usage."""
    found: dict[str, list[str]] = {n: [] for n in names}
    for source in pages:
        view = current_view(store, source)
        for path in view.entries if view else ():
            if not view.is_document(path) or not (wanted := _present(view, path, names)):
                continue
            for name in wanted:
                last = name.split(" ")[-1]
                line = next((i for i, text in enumerate(view.text(path).text.splitlines(), 1) if last in _WORD.findall(text)), None)
                if line and len(found[name]) < 3:
                    found[name].append(f"{source.partition(':')[2]}/{path}:{line}")
    return found


def _present(view: View, path: str, names: list[str]) -> list[str]:
    try:
        words = set(_WORD.findall(view.text(path).text))
    except (Unreadable, InvalidInput):
        return []
    return [n for n in names if n.split(" ")[-1] in words and (len(parts := n.split(" ")) < 2 or parts[0] in words or not parts[-1].startswith(("-", "<")))]


def opened(store: Store, project: Project, before: list[str] | None) -> list[dict[str, Any]]:
    """Public names that lost or never had a statement since the last evaluation."""
    fresh = set() if before is None else set(gaps(store)) - set(before)
    if not fresh:
        return []
    rows = [x for x in survey(store, project).rows if f"{x['source']}: {x['name']}" in fresh]
    places = _mentioned(store, _readers(store, project), [x["name"] for x in rows])
    return [{**{k: x[k] for k in ("source", "name", "kind", "path", "line")}, "mentioned": places[x["name"]]} for x in rows]


def told(rows: list[dict[str, Any]]) -> list[str]:
    """One line for each name without a statement. A command stands for its options, and a declaration that commands share is listed once."""
    names = {(x["source"], x["name"]) for x in rows}
    def above(row: dict[str, Any]) -> str | None:
        words = row["name"].split(" ")
        return next((head for n in range(1, len(words)) if (row["source"], head := " ".join(words[:n])) in names), None)
    below = Counter((x["source"], above(x)) for x in rows)
    groups: dict[tuple[Any, ...], list[dict[str, Any]]] = defaultdict(list)
    for row in rows:
        if above(row) is None:
            groups[row["source"], row["path"], row["line"], row["name"].split(" ")[-1] if row["kind"] in ("option", "argument") else row["name"]].append(row)
    lines = []
    for (source, path, line, _), members in groups.items():
        first, under = members[0], below[source, members[0]["name"]]
        also = f" and {count(under, 'name')} below it" if under else f", also in {count(len(members) - 1, 'other command')}" if len(members) > 1 else ""
        named = next((x["mentioned"][0] for x in members if x.get("mentioned")), None)
        lines.append(f"{first['name']}  {first['kind']}{also}  {source}/{path}:{line}{f'  only named at {named}' if named else ''}")
    return lines


def _present_catalog(item: dict[str, Any], rows: list[dict[str, Any]]) -> Iterator[str]:
    totals = item["totals"]
    public = sum(n for s, n in totals.items() if s in (GAP, *SEEN))
    yield f"{item['name']}  {item['kind']}  {item['source']}/{item['path']}"
    yield "  " + ", ".join([f"{totals.get('documented', 0)} of {count(public, 'public name')} documented", *(f"{totals[s]} {TOLD[s]}" for s in STATES if s != "documented" and totals.get(s))])
    for gap in item["unread"]:
        yield f"  incomplete: {gap['subject']}: {gap['detail']}"
    for language, names in item["missing"].items():
        yield f"  not in {language}: {len(names)}  {', '.join(names[:5])}{', and more' if len(names) > 5 else ''}"
    yield from (f"  {x}" for x in told([x for x in rows if x["status"] == GAP]))
    for reason in dict.fromkeys(x["reason"] for x in rows if x["status"] == "internal"):
        names = [x["name"] for x in rows if x["status"] == "internal" and x["reason"] == reason]
        yield f"  internal: {', '.join(names[:5])}{f' and {len(names) - 5} more' if len(names) > 5 else ''}. {reason}"
    leaked = [x for x in rows if x["status"] in ("internal", "hidden") and x["statements"]]
    for row in leaked[:5]:
        yield f"  {row['name']} is {'internal' if row['status'] == 'internal' else 'hidden'}, but {count(len(row['statements']), 'statement')} for readers describe it"


def inventory(config: Path, *, capture: bool = True, status: Iterable[str] = (), state_dir: Path | None = None, actor: str = "operator", clock: Clock = system_clock, permissions: Path | None = None) -> Outcome:
    project = load_project(config, state_dir=state_dir, permissions=permissions)
    wanted = set(status)
    readers = [r.named_id("source", s.id) for s in project.sources if s.role in ("publication", "translation")]
    if not readers:
        raise InvalidInput("no source has the role publication or translation, so there is no document to look into")
    if not project.registries and not any(s.role == linking.QUESTION for s in project.sources):
        raise InvalidInput("no source has the role behavior and no registry is configured, so there are no public names to look for")
    with open_store(project, readonly=False, clock=clock) as store:
        reports = take(store, project, project.sources, actor=actor, capture=capture)
        wide = sorted({*extracting.extracted(store), *readers})
        read = extracting.unread(store, extracting.refresh(store, project, wide, actor=actor), wide)
        links = linking.refresh(store, project, actor=actor)
        surface = refresh(store, project, actor=actor) or survey(store, project)
        missing = [x for x in surface.rows if x["status"] == GAP]
        places = _mentioned(store, _readers(store, project), [x["name"] for x in missing])
    for row in missing:
        row["mentioned"] = places[row["name"]]
    notes = [{"source": x["source"], **g} for x in reports for g in x["gaps"]] + read + links.notes + surface.notes
    lines, hidden = [], 0
    for item in surface.catalogs:
        block = list(_present_catalog(item, [x for x in surface.rows if x["source"] == item["source"] and (x["name"] == item["name"] or x["name"].startswith(item["name"] + " "))]))
        hidden += max(0, len(block) - SHOWN)
        lines += [*block[:SHOWN], ""]
    if wanted - {GAP}:
        lines += [f"{x['status']}  {x['name']}  {x['source']}/{x['path']}:{x['line']}{'  ' + x['reason'] if x['reason'] else ''}" for x in surface.rows if x["status"] in wanted]
    if not surface.catalogs:
        lines.append("No program and no registry was found. Only programs in Python are read. For another one, name a file that lists the public names with [[registries]].")
    lines += [unread_line(g) for g in notes[:10]]
    if hidden:
        lines.append(f"{hidden} more lines in --json")
    totals = dict(Counter(x["status"] for x in surface.rows))
    partial = completeness(reports) != "complete" or bool(read) or any(c["unread"] for c in surface.catalogs) or not surface.catalogs
    return dated(Outcome("inventory", {"totals": {s: totals.get(s, 0) for s in STATES}, "catalogs": surface.catalogs, "names": [x for x in surface.rows if not wanted or x["status"] in wanted]}, lines,
                         "findings" if missing else "ok", completeness="partial" if partial else "complete", revisions={x["source"]: x["revision"] for x in reports if x["revision"]}, diagnostics=notes,
                         suppressed=hidden), reports)
