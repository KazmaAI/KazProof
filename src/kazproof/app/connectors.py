"""What is known of connected systems, and whether a connector keeps the rules of a capture."""
from __future__ import annotations

from collections.abc import Iterable
from pathlib import Path
from typing import Any

from ..domain import records as r
from ..domain.errors import InvalidInput
from ..domain.wire import utc_text
from ..project import Project, Source, load_project
from ..sources import conformance
from ..sources.feed import REASONS, Progress, standing
from ..storage.feeds import Feed
from ..storage.store import Clock, system_clock
from . import connecting
from .capture import pick
from .outcome import Outcome, count, printable
from .workspace import open_store


def _connected(project: Project, names: Iterable[str]) -> list[Source]:
    names = list(names)
    found = [s for s in pick(project, names) if s.kind == "feed"]
    if not found or names and len(found) < len(set(names)):
        raise InvalidInput("no source of the kind feed is configured" if not names else "a connector belongs to a source of the kind feed")
    return found


def _state(progress: Progress, now: str) -> tuple[str, str]:
    """One word and, if a person has to know more, a sentence."""
    if progress.denied:
        return "denied", "the connector may no longer read it, so nothing of it is shown"
    if progress.not_before is not None and progress.not_before > now:
        return "waiting", f"the system asked to wait until {progress.not_before}"
    if progress.whole_at is None:
        return ("incomplete", "it was never read to its end" + (f", because {REASONS[progress.trouble]}" if progress.trouble else "")) if progress.trouble or progress.phase else ("unread", "it was not read yet")
    if progress.trouble or progress.phase:
        return "incomplete", "changes are missing" + (f", because {REASONS[progress.trouble]}" if progress.trouble else "")
    return "current", ""


def status(config: Path, names: Iterable[str] = (), *, state_dir: Path | None = None, clock: Clock = system_clock) -> Outcome:
    """How far each scope is known, without asking the other system."""
    project = load_project(config, state_dir=state_dir)
    now, rows, lines = utc_text(clock()), [], []
    with open_store(project) as store:
        for source in _connected(project, names):
            feed = Feed(store, r.named_id("source", source.id))
            states = {scope: feed.progress(scope) for scope in source.scopes}
            present, hidden = standing([x for x in feed.rows() if x[0] in states], [s for s, p in states.items() if p.denied])
            scopes = []
            for scope, progress in states.items():
                word, why = _state(progress, now)
                scopes.append({"scope": scope, "state": word, "detail": why, "known_until": progress.at, "listed_at": progress.whole_at})
            # Whether something is withheld is told by every capture. How much would tell more than anybody may know.
            row = {"source": source.id, "by": "program" if source.by_program else "folder", "documents": len(present), "withheld": any(hidden.values()), "scopes": scopes}
            rows.append(row)
            lines.append(f"{source.id}  {count(len(present), 'document')}" + ("  some may not be read" if row["withheld"] else ""))
            lines += [f"  {x['scope']}  {x['state']}" + (f"  known until {x['known_until']}" if x["known_until"] else "") + (f"  listed {x['listed_at']}" if x["listed_at"] else "") + (f"  {x['detail']}" if x["detail"] else "") for x in scopes]
    whole = all(x["state"] == "current" for row in rows for x in row["scopes"])
    return Outcome("connector status", {"sources": rows}, [printable(x) for x in lines], completeness="complete" if whole else "partial")


def check(config: Path, name: str, *, permissions: Path | None = None, scopes: Iterable[str] = (), limit: int = 500, pages: int = conformance.PAGES, state_dir: Path | None = None, clock: Clock = system_clock) -> Outcome:
    """Try the rules on the real connector. It is only asked for what a capture would ask as well, and nothing is stored."""
    project = load_project(config, state_dir=state_dir, permissions=permissions)
    [source] = _connected(project, [name])
    wanted = tuple(dict.fromkeys(scopes)) or source.scopes
    if strange := next((x for x in wanted if x not in source.scopes), None):
        raise InvalidInput(f"{source.id} has no scope {strange}")
    if not 1 <= limit <= 1000 or pages < 1:
        raise InvalidInput("--limit expects 1 to 1000 documents and --pages at least one page")
    if source.by_program:
        with connecting.Asking(connecting.allowed(project, source, clock()), clock(), again=1) as ask:
            trial = conformance.Trial(ask, limit=limit, pages=pages)
            tried = trial(wanted)
        told, broken = ask.told, []
    else:
        ask = connecting.Folder(source.root, lambda scope: read.get(scope, 0))
        read: dict[str, int] = {}
        trial = conformance.Trial(_noting(ask, read), single=False, limit=limit, pages=pages)
        tried = trial(wanted)
        told, broken = ask.told, ask.broken
    failed = sum(x.result == "failed" for x in tried) + len(broken)
    rows = [{"scope": x.scope, "rule": x.rule, "result": x.result, "detail": x.detail, "means": conformance.RULES[x.rule]} for x in tried]
    lines = []
    for scope in wanted:
        lines.append(f"{scope}")
        lines += [f"  {x['result']:<10}  {x['means']}" + (f". {x['detail'][0].upper()}{x['detail'][1:]}" if x["detail"] else "") for x in rows if x["scope"] == scope]
    lines += [f"no page: {x}" for x in broken] + [f"told: {x}" for x in told]
    lines.append(f"{count(failed, 'rule')} broken, {count(trial.requests, 'request')}. Nothing was recorded." if failed else f"No rule was broken, {count(trial.requests, 'request')}. Nothing was recorded.")
    result: dict[str, Any] = {"source": source.id, "requests": trial.requests, "failed": failed, "rules": rows, "no_pages": broken, "told": list(told)}
    return Outcome("connector check", result, [printable(x) for x in lines], status="findings" if failed else "ok", completeness="partial" if trial.unable else "complete")


def _noting(ask: connecting.Folder, read: dict[str, int]) -> Any:
    """A folder answers with changes that are newer than what was read, so it has to know what that is."""
    def asked(request: Any) -> Any:
        page = ask(request)
        if page is not None and page.position is not None:
            read[request.scope] = max(read.get(request.scope, 0), page.position)
        return page
    return asked
