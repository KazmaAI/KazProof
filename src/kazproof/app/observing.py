"""Recheck only what a change can touch. Direct effects come first and are never cut off."""
from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Iterable, Mapping
from contextlib import ExitStack
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from ..domain import records as r
from ..domain.errors import InvalidInput
from ..domain.wire import plain
from ..evidence.assess import SEVERITIES, Assessment
from ..evidence.links import PAIRED, WITHDRAWN, linked
from ..evidence.stated import METHOD
from ..observe.affected import Affected, find
from ..observe.graph import Graph
from ..project import Project, load_project
from ..storage.store import Clock, Store, system_clock
from . import comparing, extracting, judge_queue, linking, pairing, returning, surface
from .auditing import anchor, audit, evaluate, evaluated, examined, inputs, moment_of, never_line, never_read, packet_id, standing, summary_line
from .capture import completeness, current_view, dated, take, view_of
from .outcome import Outcome, count, unread_line
from .tracing import steps, title
from .workspace import open_store

GROUPS = 5
GAPS = 10
GONE = "gone"
WRONG, OPEN = ("contradicted", "conflict"), ("insufficient", "partial")
LABELS = ("now wrong", "lost its place", "needs a new review", "not proven", "still wrong for another reason", "now supported", "changed")


def rank(before: str | None, after: str, state: str) -> int:
    if state == "gone":
        return 1
    if state == "stale":
        return 2
    if after in WRONG:
        return 0 if before not in WRONG or before != after else 4
    if after in OPEN:
        return 3
    return 5 if before in (GONE, *WRONG, *OPEN) else 6


class Reporter:
    """Turns assessments into report rows. Rows are plain data, so that they can be stored with the run."""

    def __init__(self, store: Store, affected: Affected, *, first: bool, check: bool):
        self.store, self.affected, self.first = store, affected, first
        self.check = check  # Everything is rechecked although only the affected part should differ.

    def settle(self, row: dict[str, Any]) -> dict[str, Any]:
        """Add what the findings say, once those of the same batch are written. An open one decides alone."""
        wrong = row["after"] in WRONG and row["state"] not in ("gone", "stale")
        ids = [row["decision"], *(r.split_ref(d.supersedes)[0] for d in self.store.history(row["decision"]) if d.supersedes)]
        found = [f for i in dict.fromkeys(ids) for f in self.store.referrers(i, kind="finding", role="decisions")]
        now = [f for f in found if wrong and f.status not in (*r.IDLE, "awaiting_verification")]
        known = [f.severity for f in now or found] + [s for s in (row["severity"], (self.store.get(row["claim"]).extra or {}).get("severity")) if not now and s in SEVERITIES]
        first = min(now, key=lambda f: (SEVERITIES.index(f.severity), f.id), default=None)
        return {**row, "severity": min(known, key=SEVERITIES.index, default="Medium"), "owner": first.owner if first else None}

    def row(self, item: Assessment) -> dict[str, Any] | None:
        """What changed for a reader, read before the new answer replaces the old one."""
        if item.decision is None or item.occurrence.method in PAIRED and item.decision.method == WITHDRAWN:
            return None  # A page that was removed needs no answer. What the site still shows of it is told on its own.
        prior = self.store.find(item.decision.id)
        older = prior or (self.store.get(item.decision.supersedes) if item.decision.supersedes else None)
        before, after = older.verdict if older else None, item.decision.verdict
        if item.state not in ("gone", "stale") and older and self.store.get(item.occurrence.id).status == "missing" and item.occurrence.status != "missing":
            before = GONE  # The statement returned. What it said before it was removed is no comparison.
        missed = self.check and item.state in ("new", "revised") and item.occurrence.id not in self.affected.occurrences
        same = older is not None and older.verdict == after and older.reason == item.decision.reason
        if not missed and not self._new(item, before, after, same):
            return None
        place = item.occurrence
        told = [f.severity for f in self.store.referrers(item.decision.id, kind="finding", role="decisions")]  # A finding about several pages forgets this one when its difference is gone.
        return {"occurrence": place.id, "severity": min(told, key=SEVERITIES.index, default=None), "claim": item.claim.id, "decision": item.decision.id, "question": item.question, "text": item.claim.text,
                "source": place.source.partition(":")[2], "place": place.locator.label() if place.locator.path else place.path, "language": place.language,
                "before": before, "after": after, "state": item.state, "rank": rank(before, after, item.state),
                "reason": item.decision.reason if item.state in ("new", "revised") else "; ".join(item.reasons),
                "changes": list(item.reasons), "unexplained": missed, "path": steps(self.store, self.affected.occurrences.get(place.id, ()))}


    def _new(self, item: Assessment, before: str | None, after: str, same: bool) -> bool:
        """Leave out what an earlier run already reported and what makes no difference to a reader."""
        if item.state in ("stale", "gone"):
            packet = self.store.find(packet_id(item))
            return packet is None or packet.status == "expired"
        if before == GONE:
            return True
        if item.state == "fresh" or before == after and (same or after not in WRONG):
            return False
        return before is not None or after in WRONG or not self.first and after in OPEN


def order(rows: Iterable[Mapping[str, Any]]) -> list[dict[str, Any]]:
    return sorted((dict(x) for x in rows), key=lambda x: (x["rank"], SEVERITIES.index(x["severity"]), x["text"], x["source"], x["place"], x["question"]))


def unlinked(store: Store, affected: Affected) -> list[dict[str, Any]]:
    """Changed or new content that no recorded statement or evidence covers, and content that cannot be seen."""
    found = []
    exempt = {i for kind in ("narrative", "example") for i in store.lookup("disposition", kind, kind="claim")}
    compared = pairing.examined(store)
    read = {(c.source, c.path) for c in store.heads("coverage", method=extracting.METHOD_COVERAGE, status="checked")}

    beside = comparing.beside(store)

    def unproven(items: Iterable[r.Occurrence]) -> list[r.Occurrence]:
        """Statements that need evidence and have none, not even a document that decides and speaks of the same."""
        claims = {o.id: r.split_ref(o.claim)[0] for o in items if o.method == METHOD}
        return [o for o in items if o.id in claims and o.id not in beside and claims[o.id] not in exempt and not linked(store, claims[o.id])]
    for item in affected.sources:
        source = store.get(item.source)
        places: dict[str, list[r.Occurrence]] = defaultdict(list)
        for change in item.changes:
            if change.path not in places:
                stored = [store.get(i) for field, value in (("path", f"{item.source} {change.path}"), ("place", change.path))
                          for i in store.lookup(field, value, kind="occurrence")]
                places[change.path] = [o for o in {o.id: o for o in stored}.values() if o.source == item.source and o.method not in PAIRED and o.locator.path == change.path
                                       and o.state != "removed" and o.status == "resolved"]
            row = {"source": source.name, "path": change.path, "entity": change.entity, "name": change.name, "change": change.kind, "line": None if change.at else change.line, "at": change.at,
                   "after": change.after}
            if change.kind == "unknown":
                found.append({**row, "reason": f"cannot be checked, {change.detail}"})
            elif change.kind in ("added", "modified") and change.path:
                if (item.source, change.path) in compared:
                    continue  # The comparison with the written page covers it.
                if source.role in ("publication", "translation"):
                    covered = places[change.path] if change.entity == "file" else [
                        o for o in places[change.path] if change.line and o.locator.start_line and o.locator.start_line <= (change.end_line or change.line)
                        and (o.locator.end_line or o.locator.start_line) >= change.line]
                    if change.entity in ("file", "text") and (item.source, change.path) in read:
                        for occurrence in (new := unproven(covered))[:1]:
                            about = "new page, " if change.entity == "file" and change.kind == "added" else ""
                            found.append({**row, "line": occurrence.locator.line, "at": occurrence.locator.inside if occurrence.locator.reader else "", "after": store.get(occurrence.claim).text if len(new) == 1 else row["after"],
                                          "reason": f"{about}{count(len(new), 'statement')} without evidence"})
                    elif not covered and change.entity in ("file", "text"):
                        found.append({**row, "reason": "new page without a recorded statement" if change.entity == "file" else "text without a recorded statement"})
                elif change.kind == "added" and not any(
                        e.kind in ("selector", "inventory", "context") and _names(store.get(e.target), change)
                        for e in Graph(store).outgoing(f"path:{source.name} {change.path}")):
                    found.append({**row, "reason": f"new {change.entity} that no statement depends on"})
    return sorted(found, key=lambda x: (not x["reason"].startswith("cannot"), x["source"], x["path"], x["line"] or 0, x["name"]))


def _names(selector: r.Selector, change: Any) -> bool:
    if selector.form in ("inventory", "absence", "file"):
        return True
    return selector.form in ("key", "symbol") and change.entity != "file" and selector.key == change.name


ENTITIES = {"key": "value", "symbol": "definition", "text": "passage"}
KINDS = {"layout": "reformatted", "metadata": "with another type or language", "unknown": "not readable"}
RELATIONS = {"translation": "translations", "copy": "copies", "duplicate": "the same text", "cause": "the same cause", "parent": "parts of a larger statement",
             "topic": "the same subject"}


def related(store: Store, rows: Iterable[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """Statements worth a look because of a direct effect elsewhere. They are suggestions, not effects."""
    graph, direct = Graph(store), {x["occurrence"] for x in rows}
    groups: dict[tuple[str, str], set[str]] = defaultdict(set)
    why: dict[tuple[str, str], str] = {}
    claims: dict[str, set[str]] = {}

    def places(claim: str) -> set[str]:
        if claim not in claims:
            claims[claim] = {o.id for o in store.referrers(claim, kind="occurrence", role="claim") if o.state != "removed"}
        return claims[claim]
    texts: dict[str, list[Mapping[str, Any]]] = defaultdict(list)
    for row in rows:
        texts[row["text"]].append(row)
    for text, members in texts.items():
        for node, edges in graph.walk([x["occurrence"] for x in members], kinds=frozenset({"translation", "copy", "duplicate"})).items():
            if edges and node.startswith("occ:"):
                key = (edges[0].kind, text)
                groups[key].add(node)
                why[key] = f"{RELATIONS[edges[0].kind]} of “{text[:80]}”"
        for claim in sorted({x["claim"] for x in members}):
            for edge in graph.outgoing(claim):
                key = (edge.kind, edge.target if edge.kind == "topic" else claim)
                if edge.kind == "topic" and key not in groups:
                    groups[key] |= {p for e in graph.outgoing(edge.target) for p in places(e.target)}
                    why[key] = f"{RELATIONS['topic']} {edge.target.partition(':')[2]}"
                elif edge.kind == "parent":
                    groups[key] |= places(edge.target)
                    why[key] = f"{RELATIONS['parent']}: “{text[:80]}”"
        for row in members:
            for finding in store.referrers(row["decision"], kind="finding", role="decisions"):
                for cause in graph.outgoing(finding.id):
                    key = ("cause", cause.target)
                    if key not in groups:
                        groups[key] |= {r.split_ref(graph.record(d).occurrence)[0] for e in graph.outgoing(cause.target) for d in graph.record(e.target).decisions}
                        why[key] = f"{RELATIONS['cause']} “{graph.record(cause.target).title[:80]}”"
    order_of = list(RELATIONS)
    result = [{"relation": k[0], "anchor": k[1], "reason": why[k], "count": len(m - direct), "members": sorted(m - direct)} for k, m in groups.items() if m - direct]
    return sorted(result, key=lambda g: (order_of.index(g["relation"]), -g["count"], g["anchor"]))


def _change_lines(affected: Affected) -> list[str]:
    lines = []
    for item in affected.sources:
        counts: dict[tuple[str, str], int] = defaultdict(int)
        for change in item.changes:
            counts[ENTITIES.get(change.entity, change.entity), KINDS.get(change.kind, change.kind)] += 1
        if counts:
            lines.append(f"{item.source.partition(':')[2]}  " + ", ".join(f"{count(n, noun)} {verb}" for (noun, verb), n in sorted(counts.items())))
    return lines + [f"{x['kind']} {x['name']}  {x['change']}{' ' + ', '.join(x['fields']) if x.get('fields') else ''}" for x in affected.policy]


def _direct_lines(rows: list[dict[str, Any]]) -> list[str]:
    """Equal effects share an entry, but every place is printed."""
    groups: dict[tuple[Any, ...], list[dict[str, Any]]] = defaultdict(list)
    for row in rows:
        groups[(row["rank"], row["severity"], row["text"], row["question"], row["after"], row["reason"], row.get("owner"))].append(row)
    lines = []
    for (level, severity, text, question, after, reason, owner), members in groups.items():
        lines.append(f"{LABELS[level]}  {severity}  {f'for {owner}  ' if owner else ''}{text[:160]}")
        lines += [f"    {m['source']}/{m['place']}  {m['language']}" for m in members]
        was = members[0]["before"] or "not decided"
        if question in ("publication", "translation") and was == after and members[0]["changes"]:  # The other differences of the page are known.
            lines += [f"  {question}: still {after}", *(f"    {x[:300]}" for x in members[0]["changes"][:5])]
        else:
            lines.append(f"  {question}: {'was ' + was if level in (1, 2) else was + ' → ' + after}. {reason[:300]}".rstrip())
        origin = members[0]["path"][0]["origin"] if members[0]["path"] else ""
        if origin.startswith("path:"):
            lines.append(f"  because of {origin[5:].replace(' ', '/', 1)}")
        elif members[0]["path"]:
            lines.append(f"  because {members[0]['path'][0]['reason']}")
    return lines


def present(result: dict[str, Any], affected: Affected) -> tuple[list[str], int]:
    """The console view, and how many entries it leaves out. What a limit cut off before is counted in every total."""
    direct, gaps, groups, cut = result["direct"], result["gaps"], result["related"], Counter(result.get("more"))
    if result["quiet"] and not direct and not result["ended"] and not result["comparisons"] and not result["undocumented"]:
        return [f"No change since the evaluation at {result['base']}."], 0
    now = f", now at {result['moment']}" if result["moment"] != result["base"] else ""
    lines = [f"Compared with the evaluation at {result['base']}{now}" if result["base"] else f"First evaluation at {result['moment']}"]
    if affected.full and result["base"]:
        lines.append(f"Everything was evaluated because {affected.full}.")
    lines += ["", "Changed", *(f"  {x}" for x in _change_lines(affected))] if affected.sources or affected.policy else []
    lines += ["", f"Direct effects: {len(direct) + cut['direct']} of {count(result['assessed'], 'rechecked answer')}", *_direct_lines(direct)]
    hidden = 0
    if result["ended"]:
        lines += ["", f"Over: {count(len(result['ended']) + cut['ended'], 'exception or delay', 'exceptions or delays')}"]
        for x in result["ended"]:
            lines += [f"  {'open again' if x['status'] == 'open' else 'to verify'}  {x['severity']}  for {x['owner']}  {x['title'][:160]}", f"    {x['reason'][:300]}"]
    if result["comparisons"]:
        listed, hidden = comparing.grouped(result["comparisons"])
        lines += ["", f"In documents: {count(len(result['comparisons']) + cut['comparisons'], 'new point')}", *(f"  {x}" for x in listed)]
    if result["undocumented"]:
        rows = surface.told(result["undocumented"])
        lines += ["", f"In no document: {count(len(result['undocumented']) + cut['undocumented'], 'new public name')}", *(f"  {x}" for x in rows[:GAPS])]
        hidden += max(0, len(rows) - GAPS)
    if gaps:
        lines += ["", f"Not covered: {len(gaps) + cut['gaps']}"]
        lines += [f"  {x['source']}/{x['path']}{':' + str(x['line']) if x['line'] else ' ' + x['at'] if x['at'] else ''}  {x['reason']}  {(x['name'] or '')[:60]}".rstrip() for x in gaps[:GAPS]]
        hidden += max(0, len(gaps) - GAPS)
    if groups:
        among = "" if cut["related"] else f"{count(sum(g['count'] for g in groups), 'statement')} in "
        lines += ["", f"Related: {among}{count(len(groups) + cut['related'], 'group')}, not rechecked"]
        lines += [f"  {g['count']}  {g['reason']}" for g in groups[:GROUPS]]
        hidden += max(0, len(groups) - GROUPS)
    if hidden:
        lines.append(f"{hidden} more entries in --json")
    if rest := cut.total() - cut["changes"]:  # Changes are told as totals anyway.
        lines.append(f"{rest} more entries with a higher --limit")
    return lines, hidden + cut.total()


@dataclass
class Followed:
    """What the newest captures changed. `rows` are the answers that a reader has to know about."""

    base: dict[str, Any] | None
    affected: Affected
    rows: list[dict[str, Any]]
    assessed: int
    run: str | None
    opened: list[dict[str, Any]]  # points in documents
    unnamed: list[dict[str, Any]]  # public names that no document describes any more
    ended: list[str]  # findings whose exception or delay is over
    notes: list[dict[str, Any]]


def follow(store: Store, project: Project, moment: str, *, actor: str, full: bool = False) -> Followed:
    """Read changed pages again, link their statements, compare them and evaluate what the change can touch."""
    returning.refresh(store, actor=actor)
    read = extracting.refresh(store, project, extracting.extracted(store), actor=actor)
    links = linking.refresh(store, project, actor=actor)
    public = surface.refresh(store, project, actor=actor)
    told = surface.reported(store)
    unnamed = surface.opened(store, project, told)
    shown = pairing.refresh(store, project, actor=actor)
    pairs = comparing.follow(store, project, moment, actor=actor)
    opened = [comparing.row(store, c) for c in pairs.opened]
    base, now = evaluated(store), inputs(store, project, moment)
    affected = find(store, base, now, older=lambda i: view_of(store, store.get(i)), current=lambda s: current_view(store, s))
    only = None if full or affected.full else affected.occurrences
    noted = surface.gaps(store)
    result = Followed(base, affected, [], 0, None, opened, unnamed, [], [*read.gaps, *links.notes, *shown.notes, *pairs.notes, *(public.notes if public else [])])
    if not affected.quiet or base != now or full or noted != told:
        reporter = Reporter(store, affected, first=base is None, check=full and not affected.full)
        done = evaluate(store, project, moment, actor=actor, reuse=only is not None, only=only, operation="watch", reporter=reporter, anew=full, noted={surface.GAP: noted})
        result.rows, result.assessed, result.run, result.ended = order(plain(done.stats["rows"])), done.stats["assessed"], done.id, list(done.stats["ended"])
    return result


@dataclass
class Seen:
    """What the newest captures change for a reader, as data."""

    result: dict[str, Any]
    affected: Affected
    missing: list[dict[str, Any]]
    worse: bool  # whether anything needs attention that did not before
    complete: bool
    run: str | None


def effects(store: Store, project: Project, moment: str, reports: list[dict[str, Any]], *, actor: str, full: bool = False) -> Seen:
    done = follow(store, project, moment, actor=actor, full=full)
    base, affected, rows = done.base, done.affected, done.rows
    gaps = unlinked(store, affected) if base is not None else []
    groups = related(store, rows)
    for group in groups:
        group["titles"] = [title(store, m) for m in group["members"]]
    missing = [{"source": x["source"], **g} for x in reports for g in x["gaps"]] + done.notes
    missed = sum(x["unexplained"] for x in rows)
    if missed:
        missing.append({"source": "", "subject": "dependency index", "reason": "missed_invalidation",
                        "detail": f"{missed} answers changed that the incremental comparison would not have rechecked. This run corrected them"})
    ended = sorted(({k: getattr(f, k) for k in ("id", "status", "severity", "owner", "title", "reason")} for f in map(store.get, done.ended)), key=lambda x: (x["status"] != "open", SEVERITIES.index(x["severity"]), x["title"], x["id"]))
    result = {"base": base["moment"] if base else None, "moment": moment, "full": affected.full or ("requested" if full else ""), "assessed": done.assessed,
              "quiet": affected.quiet, "changes": [{**plain(c), **({"line": None, "end_line": None} if c.at else {})} for s in affected.sources for c in s.changes], "policy": affected.policy,
              "direct": rows, "ended": ended, "comparisons": done.opened, "undocumented": done.unnamed, "gaps": gaps, "related": groups, "never_read": never_read(store, [s.id for s in project.sources]), "standing": standing(store)}
    worse = any(x["after"] in (*WRONG, *OPEN) or x["state"] in ("stale", "gone") for x in rows) or bool(done.opened) or bool(done.unnamed) or any(x["status"] == "open" for x in ended)
    return Seen(result, affected, missing, worse, not missed and examined(result["standing"]) and not result["standing"]["unread_pages"] and completeness(reports) == "complete", done.run)


LISTS = ("changes", "direct", "ended", "comparisons", "undocumented", "gaps", "related")


def _cut(result: dict[str, Any], limit: int) -> dict[str, Any]:
    """The first entries of each list, which are the gravest, and how many there are besides."""
    more = {k: len(result[k]) - limit for k in LISTS if len(result[k]) > limit}
    short = {k: result[k][:limit] for k in LISTS}
    short["related"] = [{**x, "members": x["members"][:limit], "titles": x["titles"][:limit]} for x in short["related"]]  # `count` tells how many there are.
    return {**result, **short, "more": more}


def observe(config: Path, *, as_of: str | None = None, capture: bool = True, full: bool = False, record: bool = True, keep: bool = True, limit: int | None = None, state_dir: Path | None = None,
            actor: str = "operator", clock: Clock = system_clock, permissions: Path | None = None) -> Outcome:
    """`record` keeps the new statements and decisions. Without it they are computed the same way and only the new snapshots stay, and without `keep` not even those."""
    if limit is not None and not 1 <= limit <= 100:
        raise InvalidInput("--limit expects a number from 1 to 100")
    project = load_project(config, state_dir=state_dir, permissions=permissions)
    moment = moment_of(project, as_of, clock)
    command = "watch" if record else "impact"
    with open_store(project, readonly=False, clock=clock) as store, ExitStack() as preview:
        notes = anchor(store, project, actor=actor) if capture and record else []
        if not keep:
            preview.enter_context(store.preview())
        reports = take(store, project, project.sources, actor=actor, capture=capture)
        if not record and keep:
            preview.enter_context(store.preview())
        seen = effects(store, project, moment, reports, actor=actor, full=full)
        judge = judge_queue.told(store, project) if record else None
    result, missing = {**seen.result, "recorded": record, **({"judge": judge} if judge else {})}, seen.missing
    if limit is not None:
        result = _cut(result, limit)
    lines, hidden = present(result, seen.affected)
    lines += [f"The earlier audit cannot be confirmed. {x}" for x in notes]
    lines += [unread_line(x) for x in missing[:GAPS]]
    lines += never_line(result["standing"], result["never_read"]) if result["base"] is None or not examined(result["standing"]) else []  # Whoever chose the sources need not hear it every day.
    lines.append(f"Standing: {summary_line(result['standing'])}" if record else f"A watch would leave: {summary_line(result['standing'])}. Nothing was recorded")
    lines += judge_queue.next_lines(judge) if judge else []
    return dated(Outcome(command, result, lines, "findings" if seen.worse else "ok", completeness="complete" if seen.complete else "partial", run=seen.run if record else None,
                         revisions={x["source"]: x["revision"] for x in reports if x["revision"]}, diagnostics=missing, suppressed=hidden + max(0, len(missing) - GAPS)), reports)


def interrupted(runs: Iterable[r.Run]) -> r.Run | None:
    """The newest piece of a check that did not come to its end."""
    return next((x for x in reversed([*runs]) if x.status in ("running", "staged") and x.operation not in ("assist", "trial", "example")), None)


def resume(config: Path, *, state_dir: Path | None = None, actor: str = "operator", clock: Clock = system_clock) -> Outcome:
    """Continue the newest interrupted evaluation with the snapshots and time it started with."""
    project = load_project(config, state_dir=state_dir)
    with open_store(project, clock=clock) as store:
        run, decided = interrupted(store.runs()), evaluated(store) is not None
    if run is None:
        return Outcome("resume", {"resumed": None}, ["Nothing was interrupted."])
    if run.operation == "import":
        raise InvalidInput("an import was interrupted, repeat the import command with the same archive to continue it")
    moment = (run.stats or {}).get("moment")
    common = dict(as_of=moment, state_dir=state_dir, actor=actor, clock=clock)
    if run.operation == "compare" and not decided:
        return comparing.compare(config, capture=False, **common)
    if run.operation in ("watch", "compare") or run.operation == "link" and decided:
        return observe(config, capture=False, **common)
    return audit(config, capture=run.operation == "anchor", **common)
