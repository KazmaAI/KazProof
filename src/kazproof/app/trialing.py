"""Try a model with settled cases before anybody relies on it. Locking, asking and scoring are three steps, and the second never sees the labels."""
from __future__ import annotations

from collections import defaultdict
from collections.abc import Mapping
from dataclasses import replace
from decimal import Decimal
from pathlib import Path
import secrets
import time
import tomllib
from typing import Any

from ..assist import trial
from ..assist.budget import written
from ..domain.errors import Cancelled, Conflict, InvalidInput
from ..domain.records import Usage
from ..domain.wire import canonical, digest, loads, plain, utc_text
from ..permissions import Assistance
from ..project import load_project
from ..storage.blobs import write_atomic
from ..storage.store import Change, Clock, Store, system_clock
from .asking import Asked, ask, interrupted, provider_for
from .assisting import allowed
from .outcome import Outcome, count, table
from .workspace import open_store

CASES, LOCK = "cases.json", "lock.json"
LARGEST = 16 * 1024 * 1024


def _bytes(path: Path) -> bytes:
    try:
        if path.stat().st_size > LARGEST:
            raise InvalidInput(f"{path.name} is larger than {LARGEST // 1024 // 1024} MiB")
        return path.read_bytes()
    except OSError as error:
        raise InvalidInput(f"cannot read {path.name}: {error.strerror}") from None


def _json(kind: type, path: Path) -> Any:
    try:
        return trial.read(kind, loads(_bytes(path).decode("utf-8"), path.name), path.name)
    except UnicodeDecodeError:
        raise InvalidInput(f"{path.name} is not UTF-8") from None


def _write(path: Path, value: Any) -> None:
    write_atomic(path, (canonical(value) + "\n").encode("utf-8"))


def lock(source: Path, *, output: Path, labels: Path, seed: str | None = None, clock: Clock = system_clock) -> Outcome:
    """Settle what is right before a model is asked. The labels go to a place of their own."""
    try:
        cases = trial.read(trial.Cases, tomllib.loads(_bytes(source).decode("utf-8-sig")), source.name)
    except (tomllib.TOMLDecodeError, UnicodeDecodeError) as error:
        raise InvalidInput(f"{source.name} is no valid TOML: {error}") from None
    if output.exists() and (not output.is_dir() or any(output.iterdir())):
        raise InvalidInput(f"{output.name} is not empty. Locked cases are never replaced, choose a new folder")
    if labels.exists():
        raise InvalidInput(f"{labels.name} exists already. Labels are never replaced, choose a new file")
    if labels.resolve().is_relative_to(output.resolve()):
        raise InvalidInput("the labels must not lie in the folder with the cases, because whoever answers can read that folder")
    packet, kept, settled = trial.lock(cases, seed=seed or secrets.token_hex(16), now=utc_text(clock()))
    _write(labels, kept)
    _write(output / CASES, packet)
    _write(output / LOCK, settled)
    left = len(cases.case) - settled.count
    result = {"trial": settled.name, "lock": digest(settled), "cases": settled.count, "development": left, "labelers": settled.labelers, "causes": len({k.case.cause.casefold() for k in kept.keys}), "disputed": sum(k.case.decided is not None for k in kept.keys)}
    lines = [f"Locked {count(settled.count, 'case')} of {settled.name}. {count(left, 'case')} for practice stayed out", *table([("cases", str(output)), ("labels", str(labels)), ("people who labelled each case", settled.labelers)]),
             "Keep the labels away from everybody and everything that answers."]
    if settled.labelers < 2:
        lines.append("One person labelled them, so a result will be a rehearsal. A trial needs two who did not talk about the cases.")
    return Outcome("trial lock", result, lines, artifacts=[str(output / CASES), str(output / LOCK), str(labels)])


def _settled(folder: Path) -> trial.Lock:
    return _json(trial.Lock, folder / LOCK)


def _settings(rule: Assistance) -> str:
    """Everything that could make the same model answer differently."""
    return digest([rule.kind, rule.model, rule.effort, rule.answer, rule.address, list(rule.command), list(rule.words)])


def _noted(store: Store, stats: Mapping[str, Any]) -> trial.Answers:
    """The answers as a run noted them last."""
    return trial.read(trial.Answers, loads(store.blobs.get(stats["answers"]).decode("utf-8")), "the noted answers")


def _current(store: Store, found: trial.Answers, name: str) -> trial.Answers:
    """The newest state of these answers. The process can end between the note and the file, and then the file is one answer behind.
    An older one is refused, because whoever goes on from it can ask until the answers are right."""
    notes = [x.stats for x in store.runs("trial") if x.stats and "answers" in x.stats]
    while True:
        now = digest(found)
        if any(x["began"] == now and x["before"] != now for x in notes):
            raise InvalidInput(f"{name} holds an older state of these answers. A later run went on from it, use the file of that run")
        behind = next((x for x in notes if x["before"] == now), None)
        if behind is None:
            if all(x["answers"] != now for x in notes):
                raise InvalidInput(f"{name} does not hold the answers that this workspace received last")
            return found
        found = _noted(store, behind)


def _seen(store: Store, given: trial.Answers, cases: trial.Packet) -> tuple[int, list[str]]:
    """In how many runs the same model saw one of these cases before the answer that counts, and which other models did.
    A model stays the same under another name if the service says so, and a case in another order or with other words taken out."""
    runs = {x.id: (n, x.stats["cases"]) for n, x in enumerate(store.runs("trial")) if x.stats and "cases" in x.stats}
    shown: dict[str, list[Usage]] = defaultdict(list)
    for item in store.heads("usage"):
        if item.run in runs and item.counted != "nothing":  # Nobody saw what a service sent back at once.
            shown[runs[item.run][1][item.ordinal - 1]].append(item)
    names = {given.model, *(x for items in shown.values() for u in items if u.run in given.runs for x in (u.model, u.served_by) if x)}
    counted, earlier, others = {a.id: a.requests for a in given.answers}, set(), set()
    for case in cases.case:
        items = shown[trial.shape(case)]
        own = [u.run for u in items if u.run in given.runs]
        last = max(runs[x][0] for x in own or given.runs)  # What others saw later changes nothing.
        for item in items:
            if item.run not in given.runs and runs[item.run][0] < last:
                if names & {item.model, item.served_by}:
                    earlier.add(item.run)
                else:
                    others.add(item.model)
        if len(own) > counted.get(case.id, 0):  # An answer of the same run that is in no file.
            earlier.add(own[0])
    return len(earlier), sorted(others)


def _continued(store: Store, output: Path, settled: trial.Lock, rule: Assistance) -> trial.Answers | None:
    if not output.exists():
        return None
    found = _json(trial.Answers, output)
    if (found.lock, found.provider, found.settings) != (digest(settled), rule.name, _settings(rule)):
        raise Conflict(f"{output.name} holds the answers of another trial or model, or its settings changed. Choose a new file")
    newest = _current(store, found, output.name)
    if newest != found:
        _write(output, newest)
    return newest


def _answer(ident: str, asked: Asked, seconds: Decimal, before: trial.Answer | None, used: list[Usage]) -> trial.Answer:
    """`before` is an attempt without an answer. What it used counts as well."""
    data = asked.data if asked.status == "answered" else None
    prior = before or trial.Answer(id=ident, status="failed")
    return trial.Answer(id=ident, status=asked.status, verdict=data["verdict"] if data else None, reason=data["reason"] if data else "", citations=tuple(data["citations"]) if data else (), detail=asked.detail,
                        seconds=seconds, requests=prior.requests + len(used), input_tokens=prior.input_tokens + sum(u.input_tokens for u in used), output_tokens=prior.output_tokens + sum(u.output_tokens for u in used),
                        cost=prior.cost + sum((Decimal(u.cost) for u in used), Decimal(0)), estimated=prior.estimated or any(u.counted == "reserve" for u in used))


def run(config: Path, *, packet: Path, output: Path, permissions: Path | None, provider: str | None = None, limit: int | None = None, state_dir: Path | None = None, actor: str = "operator", clock: Clock = system_clock) -> Outcome:
    """Ask every case once, in the same way and through the same gate as in real use. A case with an answer is never asked again."""
    project = load_project(config, state_dir=state_dir, permissions=permissions)
    rule = allowed(project, provider, "trial", clock)
    settled, cases = _settled(packet), _json(trial.Packet, packet / CASES)
    trial.matching(settled, packet=cases)
    order = [c.id for c in cases.case]
    with open_store(project, readonly=False, clock=clock) as store:
        given = _continued(store, output, settled, rule)
        done, stopped = trial.asked(given.answers if given else ()), ""
        if todo := [(n, c) for n, c in enumerate(cases.case, 1) if c.id not in done][:limit]:
            work = store.start_run("trial", digest([digest(settled), rule.model]), owner=actor)
            interrupted(store, actor=actor)
            stored = digest(given) if given else None  # what is in the file now
            about = {"cases": [trial.shape(c) for c in cases.case], "began": (store.run(work.id).stats or {}).get("began", stored)}
            work.advance(work.cursor, {**(store.run(work.id).stats or {}), **about})
            given = given or trial.Answers(schema=1, lock=digest(settled), provider=rule.name, model=rule.model, settings=_settings(rule), simulated=rule.simulated, currency=rule.currency, runs=(work.id,), complete=False)
            given = replace(given, runs=tuple(dict.fromkeys((*given.runs, work.id))))
            client = provider_for(rule)
            for ordinal, case in todo:
                known, started = {u.id for u in store.heads("usage")}, time.monotonic()

                def note(change: Change, found: Asked, case: trial.Blind = case, ordinal: int = ordinal, known: set[str] = known, started: float = started) -> None:
                    """Together with the receipt, so that no answer comes back that nobody knows of."""
                    nonlocal given, stored
                    answers = {a.id: a for a in given.answers}
                    answers[case.id] = _answer(case.id, found, Decimal(f"{time.monotonic() - started:.3f}"), answers.get(case.id), [u for u in store.heads("usage") if u.id not in known])
                    given = replace(given, answers=tuple(answers[i] for i in order if i in answers), complete=len(trial.asked(answers.values())) == len(order))
                    work.advance(ordinal, {**about, "answers": store.blobs.put(canonical(given).encode("utf-8")), "before": stored})
                    stored = digest(given)
                found = ask(store, work, rule, project.permissions.digest, client, trial.question(case), ordinal=ordinal, actor=actor, keep=note)
                if found.status == "limit":
                    stopped = found.detail
                    break
                done = trial.asked(given.answers)
                _write(output, given)
                if found.status == "cancelled":
                    work.finish("cancelled", store.run(work.id).stats)
                    raise Cancelled(f"stopped after {count(len(done), 'case')}, the answers so far are kept")
                if found.final:
                    stopped = found.detail
                    break
            work.finish("completed", store.run(work.id).stats)
        earlier, others = _seen(store, given, cases) if given else (0, [])
    answers, left = given.answers if given else (), len(order) - len(done)
    result = {"trial": settled.name, "provider": rule.name, "model": rule.model, "simulated": rule.simulated, "answers": len(done), "left": left, "stopped": stopped or None, "earlier_runs": earlier, "other_models": others,
              "requests": sum(a.requests for a in answers), "cost": written(sum((a.cost for a in answers), Decimal(0))), "currency": rule.currency}
    lines = [f"{rule.name} ({rule.model}) answered {len(done)} of {count(len(order), 'case')}", *([f"Stopped: {stopped}"] if stopped else []), f"{count(left, 'case')} left. Repeat the command to go on" if left else "Compare the answers with the labels with kazproof trial score"]
    if result["earlier_runs"]:
        lines.append(f"This model saw these cases in {count(result['earlier_runs'], 'earlier run')}. Only the first run is blind")
    return Outcome("trial run", result, lines, "incomplete" if left else "ok", artifacts=[str(output)] if output.exists() else [])


def score(config: Path, *, packet: Path, labels: Path, answers: Path, output: Path | None = None, state_dir: Path | None = None, clock: Clock = system_clock) -> Outcome:
    project = load_project(config, state_dir=state_dir)
    settled, cases, kept, given = _settled(packet), _json(trial.Packet, packet / CASES), _json(trial.Labels, labels), _json(trial.Answers, answers)
    trial.matching(settled, packet=cases, labels=kept)
    if given.lock != digest(settled):
        raise InvalidInput(f"{answers.name} belongs to other cases")
    with open_store(project, clock=clock) as store:
        if _current(store, given, answers.name) != given:
            raise InvalidInput(f"{answers.name} is one answer behind, repeat kazproof trial run first")
        earlier, others = _seen(store, given, cases)
    result = trial.score(settled, kept, given, earlier=earlier, others=others)
    if output is not None:
        if output.exists():
            raise InvalidInput(f"{output.name} exists already, choose a new file")
        _write(output, result)
    return Outcome("trial score", plain(result), _told(result), "ok" if result["role"]["suggest"] else "findings", artifacts=[str(output)] if output else [])


def _of(item: dict[str, Any]) -> str:
    return f"{item['count']} of {item['of']}" + (f" ({Decimal(item['share']) * 100:.0f}%)" if item["share"] is not None else "")


def _told(x: dict[str, Any]) -> list[str]:
    cost = f"{x['cost']} {x['currency']}, {x['cost_per_correct'] or 'no'} {x['currency']} for each right verdict" if x["currency"] else "none recorded"
    lines = [f"{x['provider']} ({x['model']}){' simulated' if x['simulated'] else ''} on {x['trial']}, locked {x['locked_at']}", "",
             *table([("right verdicts", _of(x["correct"])), ("answers with a valid form", _of(x["valid_form"])), ("without a usable verdict", _of(x["without_verdict"])), ("false alarms among right statements", _of(x["false_alarms"])),
                     ("wrong statements missed", _of(x["missed"])), ("critical ones missed", _of(x["critical_missed"])), ("citations that decide the case", _of(x["citations"])), ("citations that are missing, invented or altered", f"{x['citations']['missing']}, {x['citations']['invented']}"),
                     ("requests, repeated", f"{x['requests']}, {x['repeated']}"), ("tokens in, out", f"{x['input_tokens']:,}, {x['output_tokens']:,}{' (partly the most that was possible)' if x['estimated'] else ''}"), ("seconds for one case, median, 95%", f"{x['seconds']['median']}, {x['seconds']['p95']}"), ("cost", cost)]), "",
             *table((s["title"], f"{_of(s)} right, {count(s['false_alarms'], 'false alarm')}, {s['missed']} missed, {s['without_verdict']} without a verdict") for s in x["slices"].values())]
    if mistakes := [r for r in x["rows"] if not r["correct"]]:
        lines += ["", "Mistakes"]
        for row in mistakes:
            lines.append(f"  {row['case']}: {row['expected']}, and the answer was {row['said'] or row['status']}" + (f". {row['problem']}" if row["problem"] else ""))
    role = x["role"]
    lines += ["", "This model may suggest verdicts to people." if role["suggest"] else "This result allows no use of the model.", *(f"  {y}" for y in (*role["no_trial"], *role["missed"]))]
    if role["except"]:
        lines.append(f"  Not for: {', '.join(role['except'])}")
    return [*lines, *(f"  {y}" for y in role["limits"])]
