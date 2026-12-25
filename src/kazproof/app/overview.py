"""What somebody wants to know first about a project: the last check, what waits, what is new, and what was not read. Looking changes nothing."""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import replace
from datetime import datetime
from pathlib import Path
from typing import Any

from ..domain import records as r
from ..domain.wire import utc_text
from ..evidence import judged
from ..evidence.links import PAIRED
from ..project import Project, load_project
from ..sources.manifest import Manifest
from ..storage.store import Clock, Store, system_clock
from . import comparing, extracting, judge_queue, linking, listing, observing, pairs, present, searching, upcoming
from .auditing import never_read, reach, standing
from .capture import completeness, manifest_of, take
from .following import last_evaluation
from .listing import CHANGES, CHECKS, NOT_ASKED, SHOWN, STATES, TOLD, File, Open, counts_line
from .outcome import Outcome, count, table
from .workspace import made, open_store

RUNS = 5
TROUBLE = ("refused", "partly", "unknown", *listing.UNSEEN)  # states of a file that somebody has to know about
STEPS = {
    "add": "put documents into the folders of the project, there is none yet", "check": "check now, with kazproof audit", "continue": "go on where the check was stopped, with kazproof resume", "wait": "a check is under way, wait until it has ended",
    "judge": "let the AI judge look at what the rules found. kazproof agent prompt work prints the text for your agent, and kazproof judge run asks a permitted model",
    "review": "look at what waits for a person, with kazproof next", "correct": "go on with the corrections, with kazproof next", "documents": "look at the documents that were not read, with kazproof documents", "report": "write a report with kazproof report, or check again after the next change",
}


# What is new since the check before -------------------------------------------------------------------------------

def _manifests(store: Store, run: r.Run) -> dict[str, Manifest]:
    return {name: manifest_of(store, found) for name, ident in run.stats["snapshots"].items() if ident and (found := store.find(ident)) is not None}


def _urgent(store: Store, today: present.Today, item: Any) -> tuple[int, int, int, str]:
    """In the order of `next`: first what is sure, there findings first and the gravest of them, then what documents say differently."""
    if item.kind == "finding":
        return upcoming.STAGES.index(upcoming.finding_stage(store, today, item)), 0, r.SEVERITIES.index(item.severity), item.id
    if item.kind == "comparison" and item.relation in comparing.WORK:
        return upcoming.STAGES.index(upcoming.comparison_stage(item.relation)), 1, comparing.urgency(item.relation, item.differences), item.id
    return upcoming.STAGES.index("question"), 2, 0, item.id


def _described(store: Store, today: present.Today, item: Any, change: str, judge: bool) -> dict[str, Any]:
    """What a person has to know to decide whether to look. A finding about two whole pages shows what the page says there, and never the statement that both agree, which nobody wrote."""
    found = listing.point(store, item, judge)
    first = comparing.place(store, found.occurrences[0]) if found.occurrences else None
    whole = store.get(found.occurrences[0]).method in PAIRED if first else False
    answer = store.get(item.decisions[0]) if item.kind == "finding" and whole else None
    about = {k: first[k] if first else None for k in ("text", "language", "source", "path", "line")} | ({"text": searching.pages_of(store, today, answer, item).get("shown", "") if answer else "", "line": None} if whole else {})
    return {**found.wire, "change": change, "told": item.actual or item.title if item.kind == "finding" else item.reason if whole else "", **about, **(today.beside(store.get(found.occurrences[0])) if found.occurrences and not whole else {})}


def _since(store: Store, before: r.Run, last: r.Run, judge: bool) -> dict[str, Any]:
    """Files that differ between two checks, and what waits now and did not then, or the other way round."""
    old, new, same = _manifests(store, before), _manifests(store, last), {k for k, v in before.stats["snapshots"].items() if v == last.stats["snapshots"].get(k)}
    new |= {name: replace(old[name], entries=()) for name in old if name not in last.stats["snapshots"]}  # The project names it no more.
    changed = [{"source": name, "path": path, "change": change, "before": earlier or None} for name in new if name not in same for path, (change, earlier) in sorted(listing.apart(old.get(name), new[name]).items())]
    event = before.stats.get("event") or store.event_at(before.finished_at or before.started_at)
    found = []
    for ident in store.changed_since(event, ("finding", "comparison", "packet")):
        then, now = store.until(ident, event), store.find(ident)
        if now is not None and (waits := listing.waits(now)) != (then is not None and listing.waits(then)):
            found.append(("new" if waits else "over", now))
    today = present.newest(store)
    found.sort(key=lambda x: (x[0] == "over", _urgent(store, today, x[1])))
    shown = [*[x for x in found if x[0] != "over"][:SHOWN], *[x for x in found if x[0] == "over"][:SHOWN]]
    return {"files": {k: n for k in CHANGES if (n := sum(x["change"] == k for x in changed))}, "listed_files": changed[:SHOWN],
            "points": {k: n for k in ("new", "over") if (n := sum(x[0] == k for x in found))}, "listed_points": [_described(store, today, item, change, judge) for change, item in shown]}


# The overview -----------------------------------------------------------------------------------------------------

BEGINS = {"rule": ("place where a document that decides or other evidence seems to say otherwise", "places where a document that decides or other evidence seems to say otherwise"), "translation": ("difference between two languages of which one is known to be wrong", "differences between two languages of which one is known to be wrong"),
          "sure": ("difference about which no document decides", "differences about which no document decides"), "question": ("open question", "open questions"), "past": ("finding of an earlier audit whose sentence is gone", "findings of an earlier audit whose sentences are gone")}


def _run(run: r.Run) -> dict[str, Any]:
    return {"run": run.id, "operation": run.operation, "status": run.status, "began": run.started_at, "finished": run.finished_at, "moment": (run.stats or {}).get("moment")}


def _fitting(project: Project) -> list[str]:
    """Commands that check something in this project. The others would refuse or find nothing to look at."""
    return [name for name, fits in (
        ("compare", bool(comparing.published(project)) or any(s.role in extracting.ROLES and s.id in x.authority for x in project.rules for s in project.sources)),
        ("translations", bool(project.translations)), ("site", bool(project.sites)), ("inventory", bool(project.registries) or any(s.role == linking.QUESTION for s in project.sources))) if fits]


def _next(result: Mapping[str, Any]) -> str:
    """The one step that makes sense now."""
    now, files = result["now"], result["files"]
    if (halted := result["interrupted"]) is not None:
        return "wait" if halted["under_way"] else "continue"
    if result["check"] is None:
        empty = now is not None and not any(n for k, n in files.items() if k != "left-out") and all(x["asked"] and not x["gaps"] for x in result["sources"])
        return "add" if empty else "check"
    if set(result["outdated"]) - {"statements"} or now and now["files"]:
        return "check"
    if result["judge"]["on"] and result["judge"]["waiting"]["total"]:
        return "judge"
    if result["waiting"]["total"]:
        return "review" if result["waiting"]["decide"] else "correct"
    if result["outdated"]:  # Somebody decided something, and only the next check tells what follows from it.
        return "check"
    return "documents" if any(files.get(k) for k in TROUBLE if k not in listing.UNSEEN) or files.get("waiting") or result["never_read"] or any(x["gaps"] for x in result["sources"]) else "report"


def _checked(store: Store, project: Project) -> tuple[dict[str, Any], Open]:
    """What the stored checks say."""
    runs = store.runs()
    halted = observing.interrupted(runs)  # Of the same list, because another program can begin a run meanwhile.
    done = [x for x in runs if x.status == "completed" and x.operation in CHECKS]
    if halted is not None and done and runs.index(halted) < runs.index(done[-1]):
        halted = None  # A later check came to its end.
    state, waits, reports = listing.once("standing", store, standing), listing.waiting(store, project), take(store, project, project.sources, actor="", capture=False)
    corrected = sum(p.kind == "finding" and p.status == "awaiting_verification" for p in waits.points)  # Counted apart from what is still wrong, as `kazproof review search` does.
    apart = len(store.lookup("status", "uncompared", kind="finding"))  # Nobody corrected these, and nobody compares them now.
    severity, relations = waits.grades("finding", r.SEVERITIES), waits.grades("comparison", comparing.WORK)
    came = reach(state, completeness(reports)) if done else ""
    return {"begun": store.count("snapshot") > 0, "compared": store.ran("compare"), "check": _run(done[-1]) if done else None, "before": _run(done[-2]) if len(done) > 1 else None, "runs": [_run(x) for x in reversed(done[-RUNS:])],
            "interrupted": {**_run(halted), "under_way": store.under_way(halted.operation)} if halted else None, "outdated": upcoming.stale(store, project, last_evaluation(store)) if done else [],
            "since": _since(store, done[-2], done[-1], project.judge) if len(done) > 1 else None, "standing": state, "never_read": never_read(store, [s.id for s in project.sources]), "earlier": sum(1 for _, audit in store.values("finding", "origin.namespace") if audit),
            "complete": came in ("complete", "waiting"), "reach": came, "judge": listing.once(f"judge {project.judge}", store, lambda known: {**judge_queue.told(known, project), "judged": judged.verdicts(known)}) if done else {"on": project.judge, **NOBODY},
            "begin": waits.begin(), "waiting": {"total": sum(waits.kinds.values()), "decide": waits.decide, "correct": len(waits.points) - waits.decide - corrected, "kinds": waits.kinds, "findings": sum(severity.values()), "severity": severity, "relations": relations,
                        "corrected": corrected, "uncompared": apart}}, waits


NOBODY: Mapping[str, Any] = {"waiting": judge_queue.counted(()), "judged": 0}  # was judged, and nothing waits
NOTHING: Mapping[str, Any] = {"begun": False, "compared": False, "check": None, "before": None, "runs": [], "interrupted": None, "outdated": [], "since": None, "standing": None, "never_read": [], "earlier": 0, "complete": False, "reach": "", "begin": None,
                              "waiting": {"total": 0, "decide": 0, "correct": 0, "kinds": {}, "findings": 0, "severity": {}, "relations": {}, "corrected": 0, "uncompared": 0}}


def _seen(store: Store | None, project: Project, at: datetime | None) -> dict[str, Any]:
    views = listing.views_of(store, project)
    now = listing.look(project, {k: v.manifest for k, v in views.items()}, at) if at else None
    told, waits = _checked(store, project) if store else ({**NOTHING, "judge": {"on": project.judge, **NOBODY}}, Open())
    rows = listing.every(store, project, views, now, waits.points)
    deciding = {s.id for s in project.sources if s.role == "obligation"}  # What cannot be read there decides nothing, and nobody sees that in the results. So each of them is named, and first.
    unread, changed = sorted((x for x in rows if x.state in TROUBLE), key=lambda x: (x.source not in deciding, STATES.index(x.state))), [x for x in rows if x.change]
    told |= {"workspace": store is not None, "files": {k: n for k in STATES if (n := sum(x.state == k for x in rows))}, "statements": sum(x.statements for x in rows), "sources": listing.sources(store, project, views, rows, now),
             "unread": len(unread), "listed": [{**listing.wire(store, x), "decides": x.source in deciding} for n, x in enumerate(unread) if n < SHOWN or x.source in deciding], "now": None if now is None else _disk(now, changed), "languages": pairs.captured(project, views), "aside": comparing.aside(store) if store else []}
    return told


def _disk(now: listing.Now, changed: list[File]) -> dict[str, Any]:
    return {"files": {k: n for k in CHANGES if (n := sum(x.change == k for x in changed))}, "listed": [{"source": x.source, "path": x.path, "change": x.change, "before": x.before or None} for x in changed[:SHOWN]],
            "not_asked": sorted(k for k, v in now.silent.items() if v == NOT_ASKED)}


def status(config: Path, *, compare: bool = False, state_dir: Path | None = None, permissions: Path | None = None, clock: Clock = system_clock) -> Outcome:
    """`compare` also holds the files as they are now against the last capture."""
    project = load_project(config, state_dir=state_dir, permissions=permissions)
    result: dict[str, Any] = {"project": project.project, "seen_at": utc_text(clock()), "as_of": utc_text(project.as_of), "checks": _fitting(project)}
    if made(project):
        with open_store(project, clock=clock) as store:
            result |= _seen(store, project, clock() if compare else None)
    else:
        result |= _seen(None, project, clock() if compare else None)
    result["next"] = _next(result)
    current = result["reach"] == "complete" and not result["outdated"] and not result["interrupted"] and not (result["now"] and result["now"]["files"])
    return Outcome("status", result, _lines(result), "findings" if result["waiting"]["total"] else "ok", completeness="unknown" if result["check"] is None else "complete" if current else "partial",
                   run=result["check"]["run"] if result["check"] else None)


def _lines(result: Mapping[str, Any]) -> list[str]:
    check, halted, waiting, now = result["check"], result["interrupted"], result["waiting"], result["now"]
    lines = [f"{result['project']}  " + (f"last checked {check['finished']}, judged for {check['moment']}" if check else "a check was begun and has no result yet" if result["begun"] else "not checked yet")]
    if halted:
        lines.append(f"{halted['operation']} is under way since {halted['began']}" if halted["under_way"] else f"{halted['operation']} was begun {halted['began']} and stopped before its end. What it stored until then is kept")
    if result["begun"]:
        judge = result["judge"]
        lines += table([*([("waiting for the AI judge", judge_queue.counts_line(judge["waiting"]))] if judge["waiting"]["total"] else []), *([("judged by AI", judge["judged"])] if judge["judged"] else []), ("waiting for a person", counts_line(waiting["kinds"]) or 0), *([("open findings", counts_line(waiting["severity"]) + (f". {n} of them found by rules, not judged yet" if (n := result["standing"]["doubted"]) else ""))] if waiting["severity"] else []), *([("corrected, not verified", waiting["corrected"])] if waiting["corrected"] else []), *([("no longer compared", waiting["uncompared"])] if waiting["uncompared"] else []),
                        *([("points in documents", counts_line(waiting["relations"]))] if waiting["relations"] else []), ("statements", result["statements"])])
    if (begin := result["begin"]) and result["next"] != "judge":  # As long as something waits for the judge, that comes first.
        lines.append(f"Begin with {count(begin['count'], *BEGINS[begin['stage']])}" + (f". {begin['document']} decides about {begin['places']} of them, so one look at it settles many" if begin["places"] > 1 else ""))
    lines += [f"The pages in {x} are not compared with the same pages in {result['languages']['pairs'][0]['original']}. kazproof settings pairs shows which ones belong together" for x in pairs.not_compared(result["languages"])]
    if result["standing"] and result["standing"]["stated"]:
        lines.append(f"Without evidence, but with a value, a denial or a duty: {result['standing']['stated']}. No document that decides was found for them, and KazProof does not understand every wording. kazproof statements --lacking evidence shows them first, with the nearest one that decides")
    if result["outdated"]:
        lines.append(f"Changed since the check: {', '.join(result['outdated'])}")
    if now and now["files"]:
        lines.append(f"Files that differ from the last capture: {counts_line(now['files'])}")
    if now and now["not_asked"]:
        lines.append(f"Not looked at now, so nobody knows whether something changed there: {', '.join(now['not_asked'])}")
    if since := result["since"]:
        lines.append(f"Since the check of {result['before']['finished']}: files {counts_line(since['files']) or 'as before'}, points {counts_line(since['points']) or 'as before'}")
    for row in result["sources"]:
        lines.append(f"{row['source']}  {row['role']}  {counts_line(row['files']) or ('no file' if row['captured'] or now else 'not captured yet')}")
        lines += [f"  {g['subject']} ({g['reason']}) {g['detail']}".rstrip() for g in row["gaps"]]
    lines += comparing.aside_lines(result["aside"])
    lines += [f"  {x['source']}/{x['path']}  {TOLD[x['state']]}" + (f", {listing.LEADS.get(x['why'][0]['reason'], '')} {x['why'][0]['detail'] or x['why'][0]['reason']}".replace(",  ", ", ") if x["why"] else "") + (f". {said}" if (said := listing.unheard(x)) else "") for x in result["listed"]]
    if result["unread"] > len(result["listed"]):
        lines.append(f"  {result['unread'] - len(result['listed'])} more, see kazproof documents {' '.join(f'--state {x}' for x in TROUBLE)}")
    if check and result["reach"] != "complete":
        lines.append("Incomplete. Something was not read, could not be compared, or waits for a person")
    return [*lines, f"Next: {STEPS[result['next']]}"]
