"""A person lets an AI program that is installed on this computer judge a project. That writes a permission file outside of the project and sends nothing."""
from __future__ import annotations

from collections.abc import Iterable
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from pathlib import Path
from typing import Any

from ..assist import installed, known
from ..assist.budget import Amount, spent
from ..domain.errors import Conflict, InvalidInput, NotFound, NotPermitted
from ..domain.wire import canonical
from ..permissions import Assistance, apart, ending, parse_permissions
from ..project import Project, load_project
from ..storage.blobs import write_atomic
from ..storage.store import Clock, system_clock
from .outcome import Outcome, count, quoted, table
from .starting import _stands, _straight, without
from .workspace import made, open_store

PURPOSE = "judge"
REQUESTS, MOST = 200, 10_000  # one for each page, a second one for some pages with code, one more for a page with a refused answer, and one for all pages together
DAYS = 90  # until a permission ends by itself, if nobody names a day
SECONDS, ANSWER = 540, 32_000  # for one answer. What a model thinks counts as part of it
INPUT, OUTPUT = 40_000, 32_000  # tokens for each request, on average
LEAST = 1_000_000  # tokens to read, so that a few requests about large pages with code fit at the same time
BEGIN = """# What KazProof may do for the project {name}.
# This file belongs to you and not to the project. docs/FORMATS.md explains every key.
schema = 1
project = {name}
"""
SENT = "each page as a whole with its versions, the documents, code and settings that decide, mostly as whole files, the names of the other files, and what rules and an AI said before. Only from the sources below"
PLAN = "It uses your own plan for {0}. KazProof cannot see how much of that plan is left"
NOBODY = "nobody allowed a model for this project yet, so nothing is sent. kazproof judge programs lists the AI programs of this computer, and kazproof judge allow with the project file and your name lets one of them judge. Or name a permission file with --permissions"


# What is there ----------------------------------------------------------------------------------------------------

def _seen(one: known.Known) -> dict[str, Any]:
    path = one.find()
    state = "missing" if path is None else "untried" if one.untried else "ready"
    return {"name": one.name, "title": one.title, "maker": one.maker, "state": state, "path": path, "version": installed.version(path) if path and state == "ready" else "", "models": list(one.models), "efforts": list(one.efforts), "effort": one.effort, "why": one.untried}


def programs() -> Outcome:
    """Each program that is ready is started once to ask for its version, and nothing else."""
    with ThreadPoolExecutor(len(known.ALL)) as pool:
        rows = list(pool.map(_seen, known.ALL))
    ready = [x["name"] for x in rows if x["state"] == "ready"]
    lines = []
    for x in rows:
        told = {"ready": f"ready{', version ' + x['version'] if x['version'] else ''}", "missing": "not found on this computer", "untried": f"found, but not tried with KazProof, so it is not offered: {x['why']}"}[x["state"]]
        lines += [f"{x['name']:<9} {x['title']}: {told}", *([f"          models {', '.join(x['models'])}. The texts go to {x['maker']}"] if x["state"] == "ready" else [])]
    return Outcome("judge programs", {"programs": rows, "chosen": ready[0] if ready else None}, [*lines, "Nothing was sent. " + (f"Let one judge with kazproof judge allow, the project file and your name, for example --program {ready[0]} --actor NAME" if ready else "Install one of them, or give the text of kazproof agent prompt work to an agent of your choice")])


# The permission ---------------------------------------------------------------------------------------------------

def _used(project: Project, name: str, clock: Clock) -> Amount:
    """The limits of a permission count everything that was ever asked under its name. A new one begins above that."""
    if not made(project):
        return Amount()
    with open_store(project, clock=clock) as store:
        return spent(name, store.heads("usage"))


def _table(rule: Assistance, path: str, until: str, actor: str, day: str) -> str:
    rows: list[tuple[str, Any]] = [("name", rule.name), ("kind", "program"), ("program", rule.program), ("path", path), ("model", rule.model), *([("effort", rule.effort)] if rule.effort else []), ("sources", list(rule.sources)), ("purposes", [PURPOSE]), *([("words", list(rule.words))] if rule.words else []),
                                   ("retention", rule.retention), ("until", until), ("calls", rule.calls), ("input_tokens", rule.input_tokens), ("output_tokens", rule.output_tokens), ("seconds", rule.seconds), ("answer", rule.answer)]
    return f"\n[[assistance]]\n# {canonical(actor)} allowed this on {day}\n" + "".join(f"{k} = {canonical(v)}\n" for k, v in rows)


def _written(place: Path, raw: bytes | None, after: str) -> None:
    place.parent.mkdir(parents=True, exist_ok=True)
    if _stands(place) != raw:
        raise Conflict("the permission file was changed by somebody else at the same time. Nothing was written, try again")
    write_atomic(place, after.encode("utf-8"))


def _text(raw: bytes) -> str:
    try:
        return raw.decode("utf-8-sig")
    except ValueError:
        raise InvalidInput("cannot read the permission file") from None


def _choice(program: str, model: str | None, effort: str | None) -> tuple[known.Known, str, str, str]:
    one = known.BY_NAME[program]
    if one.untried:
        raise NotPermitted(f"{one.title} cannot judge here yet: {one.untried}")
    if (path := one.find()) is None:
        raise NotFound(f"{one.title} was not found on this computer")
    if effort and effort not in one.efforts:
        raise InvalidInput(f"{one.title} takes one of {', '.join(one.efforts)} as its effort")
    return one, path, model or one.models[0], effort or one.effort


def allow(config: Path, *, program: str, permissions: Path, model: str | None = None, effort: str | None = None, requests: int = REQUESTS, until: str | None = None, sources: Iterable[str] = (), hide: Iterable[str] = (),
          state_dir: Path | None = None, actor: str = "operator", clock: Clock = system_clock) -> Outcome:
    """Everything else in the permission file stays word by word. A former permission of the same program is replaced, and the words that it keeps secret are taken over."""
    project, now = load_project(config, state_dir=state_dir), clock()
    one, path, model, effort = _choice(program, model, effort)
    every = [x.id for x in project.sources]
    if strange := next((x for x in sources if x not in every), None):
        raise InvalidInput(f"{strange} is no source of this project, those are {', '.join(every)}")
    if not 1 <= requests <= MOST:
        raise InvalidInput(f"--requests expected a number from 1 to {MOST}")
    base, place = config.resolve().parent, _straight(permissions)
    apart(place, base)
    raw = _stands(place)
    before = BEGIN.format(name=canonical(project.project)) if raw is None else _text(raw)
    former = next((x for x in parse_permissions(before.encode("utf-8"), project.project, base).assistance if x.name == program), None)
    if former is not None and former.kind != "program":
        raise Conflict(f"the permission file already allows another model under the name {program}. Give that one another name first")
    used = _used(project, program, clock)
    rule = Assistance(program, "program", model, tuple(sources) or tuple(every), (PURPOSE,), now, used.calls + requests, used.input_tokens + max(LEAST, requests * INPUT), used.output_tokens + requests * OUTPUT, effort=effort, program=program, seconds=SECONDS, answer=ANSWER,
                      words=tuple(dict.fromkeys([*(former.words if former else ()), *hide])), retention=f"The texts go to {one.receiver(model)}. {PLAN.format(one.title)}. What is kept there follows from the terms and settings of that plan.")
    text = _table(rule, path, until or f"{now + timedelta(days=DAYS):%Y-%m-%d}", actor, f"{now:%Y-%m-%d}")
    after = without(before, "assistance", "name", [program]).rstrip("\n") + "\n" + text
    rule = next(x for x in parse_permissions(after.encode("utf-8"), project.project, base).assistance if x.name == program)  # As every later command reads it, so also the checks of the path and the day.
    if rule.until <= now:
        raise InvalidInput("--until names a day that is over")
    _written(place, raw, after)
    result = {"project": project.project, "program": program, "title": one.title, "receiver": one.receiver(model), "model": model, "effort": effort, "sources": list(rule.sources), "requests": requests, "used": used.calls, "input_tokens": rule.input_tokens - used.input_tokens, "output_tokens": rule.output_tokens - used.output_tokens,
              "until": ending(rule.until), "hidden": len(rule.words), "file": str(place), "replaced": former is not None}
    return Outcome("judge allow", result, [
        f"{one.title} may judge this project now. Nothing was sent yet.",
        *table([("Who gets the texts", one.receiver(model)), ("What is sent", SENT), ("Model", model + (f", effort {effort}" if effort else "")), ("Sources", ", ".join(rule.sources)),
                ("At most", f"{count(requests, 'request')}, {result['input_tokens']:,} tokens in and {result['output_tokens']:,} out" + (f", besides the {used.calls:,} until now" if used.calls else "")), ("Until", ending(rule.until)),
                ("Price", f"none for a request. {PLAN.format(one.title)}"), ("Taken out", "keys, passwords and addresses, as far as KazProof knows their form" + (f", and {count(len(rule.words), 'word')} of yours" if rule.words else "")), ("Written to", place)]),
        f"See what would be sent: kazproof judge run {quoted(config)} --provider {program} --dry-run",
        f"Begin: kazproof judge run {quoted(config)} --provider {program}",
        f"Take it back: kazproof judge forbid {quoted(config)} --program {program}"])


def forbid(config: Path, *, program: str, permissions: Path) -> Outcome:
    """Take the permission of a program back. What it judged stays."""
    project, base, place = load_project(config), config.resolve().parent, _straight(permissions)
    apart(place, base)
    raw, one = _stands(place), known.BY_NAME[program]
    before = "" if raw is None else _text(raw)
    held = raw is not None and any(x.name == program and x.kind == "program" for x in parse_permissions(raw, project.project, base).assistance)
    if held:
        after = without(before, "assistance", "name", [program])
        parse_permissions(after.encode("utf-8"), project.project, base)
        _written(place, raw, after)
    return Outcome("judge forbid", {"project": project.project, "program": program, "changed": held}, [f"{one.title} gets nothing of this project any more. What it judged is kept" if held else f"{one.title} had no permission for this project"])
