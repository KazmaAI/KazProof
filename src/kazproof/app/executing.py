"""Execute examples of the documentation, if the operator permits it and the place for them holds."""
from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import replace
from decimal import Decimal
from pathlib import Path
import time
from typing import Any

from ..domain import records as r
from ..domain.errors import Cancelled, Conflict, InvalidInput, NotPermitted
from ..domain.wire import canonical, digest, digest_bytes, loads, plain, utc_text
from ..execute import examples as x
from ..execute.place import KINDS, Place, name_of
from ..permissions import Execution
from ..project import Example, Project, load_project
from ..storage.blobs import write_atomic
from ..storage.store import Clock, Store, system_clock
from .capture import current_view
from .outcome import Outcome, count, table
from .waiting import attend
from .workspace import open_store, outside

METHOD = "example-run"
ENDING = 20  # seconds for a run that was told to stop
LIMITS = ("seconds", "memory", "processes", "disk", "output")
TOLD = {"passed": "passed", "failed": "failed", "error": "says nothing"}


def cancelled() -> bool:
    """Checked while an example runs. Tests replace it."""
    return False


def place_for(rule: Execution, workspace: str) -> Place:
    return KINDS[rule.isolation](rule, workspace)


def workspace_of(project: Project) -> str:
    """Marks the places of this workspace without telling where it is."""
    return digest(str(project.state))[:32]


def _chosen(project: Project, idents: Iterable[str]) -> list[Example]:
    known = {e.id: e for e in project.examples}
    if not known:
        raise InvalidInput("the project defines no examples")
    if unknown := next((i for i in idents if i not in known), None):
        raise InvalidInput(f"there is no example {unknown}, the project defines {', '.join(known)}")
    return [known[i] for i in dict.fromkeys(idents)] or list(known.values())


def _planned(store: Store, example: Example) -> x.Plan:
    return x.plan(example, lambda source: current_view(store, r.named_id("source", source)))


def _permitted(rule: Execution, plan: x.Plan) -> None:
    """The project says what an example is, and only the permission file whether it may be executed."""
    ident = plan.example.id
    if ident not in rule.examples:
        raise NotPermitted(f"{rule.name} does not allow the example {ident}")
    if closed := sorted(set(plan.snapshots) - set(rule.sources)):
        raise NotPermitted(f"{ident} needs files of {', '.join(closed)}, which {rule.name} does not allow")
    if rule.reviewed and plan.digest not in rule.reviewed:
        raise NotPermitted(f"{ident} is not what somebody reviewed. Look at it with kazproof example show, and add its digest {plan.digest} to the permission")


def _last(store: Store, ident: str) -> tuple[r.Receipt, dict[str, Any]] | None:
    found = store.find(r.make_id("receipt", "example", ident))
    return (found, loads(store.blobs.get(found.artifact).decode("utf-8"), "the record of the run")) if found else None


def listing(config: Path, *, state_dir: Path | None = None) -> Outcome:
    project = load_project(config, state_dir=state_dir)
    rows = []
    with open_store(project) as store:
        for example in project.examples:
            last, problem, now = _last(store, example.id), "", None
            try:
                now = _planned(store, example)
            except Conflict as error:
                problem = str(error)
            rows.append({"id": example.id, "source": example.source, "path": example.path, "line": now.line if now else None, "problem": problem or None, "digest": now.digest if now else None, "controls": len(example.controls),
                         "last": {"outcome": last[0].outcome, "at": last[0].performed_at, "reason": last[1]["reason"], "current": bool(now) and last[1]["digest"] == now.digest} if last else None})
    lines = []
    for row in rows:
        state = row["problem"] or ("never executed" if not row["last"] else f"{TOLD[row['last']['outcome']]} {row['last']['at']}{'' if row['last']['current'] else ', and it changed since then'}")
        line = f":{row['line']}" if row["line"] else ""
        lines += [f"{row['id']}  {row['source']}/{row['path']}{line}", f"  {state}"]
    return Outcome("example list", {"examples": rows}, lines or ["The project defines no examples"])


def show(config: Path, ident: str, *, permissions: Path | None = None, place: str | None = None, state_dir: Path | None = None, clock: Clock = system_clock) -> Outcome:
    """Everything that would be executed, word by word. Nothing is."""
    project = load_project(config, state_dir=state_dir, permissions=permissions)
    example, = _chosen(project, [ident])
    with open_store(project) as store:
        plan = _planned(store, example)
    files = [{"path": k, "size": len(v), "digest": digest_bytes(v)} for k, v in sorted(plan.files.items())]
    result = {"id": ident, "digest": plan.digest, "place": f"{example.source}/{example.path}:{plan.line}", "snapshots": dict(plan.snapshots), "sample": plan.sample, "file": example.file, "run": list(example.run), "files": files,
              "expect": plain(example.expect), "printed": plan.printed, "controls": plain(example.controls), "permitted": None, "command": None}
    lines = [f"{ident}  {result['place']}", "", *(f"  {y}" for y in plan.sample.rstrip("\n").split("\n")), "", *table([("written to", example.file), ("executed", " ".join(example.run)), ("other files", str(len(files) - 1)), ("exit code", str(example.expect.code)),
             *(("output has", y) for y in example.expect.output), *(("output has not", y) for y in example.expect.absent), *([("output as on the page", " ".join(plan.printed.split())[:120])] if plan.printed else []),
             *(("file", k + (f" with {', '.join(v)}" if v else "")) for k, v in example.expect.files.items()),
             *((f"mistake {c.id}", f"without {c.without}" if c.without else f"“{' '.join(c.replace.split())}” becomes “{' '.join(c.by.split())}”") for c in example.controls), ("digest", plan.digest)])]
    if permissions is not None:
        rule = project.permissions.to_execute(place, clock())
        try:
            _permitted(rule, plan)
            result["permitted"] = True
        except NotPermitted as error:
            result["permitted"] = False
            lines += ["", f"Not permitted: {error}"]
        if result["permitted"]:
            lines += ["", f"{rule.name} allows it with {rule.isolation}: {_limits(rule)}"]
    return Outcome("example show", result, [*lines, "Nothing was executed."])


def _limits(rule: Execution) -> str:
    return f"{rule.seconds} s, {rule.memory} MiB of memory, {rule.processes} processes, {rule.disk} MiB of storage, {rule.output} KiB of output"


class _Runner:
    """All runs of one command in one kind of place."""

    def __init__(self, place: Place, rule: Execution, renew: Callable[[], None]):
        self.place, self.rule, self.renew = place, rule, renew
        self.places = 0

    def once(self, files: dict[str, bytes], command: tuple[str, ...]) -> x.Attempt:
        """One place for one run. It is gone when this returns, or an exception says that it is not."""
        self.renew()  # The workspace stays with this command for the longest run.
        name, started = name_of(), time.monotonic()
        self.places += 1
        done, stopped = None, False
        try:
            done, stopped = attend(lambda: self.place.run(files, command, name), self.place.stop, ending=ENDING, cancelled=cancelled)
        finally:
            seconds = Decimal(f"{time.monotonic() - started:.3f}")
            left = self.place.clean(name, late=stopped or bool(getattr(done, "stopped", "")))
        if left:
            raise Conflict(f"{left}. Remove it before you go on")
        if stopped:
            raise Cancelled("stopped by the operator, and the place is gone")
        if isinstance(done, BaseException):
            raise done
        found = x.attempt(done, self.rule, seconds, looked=not command)
        return x.without_facts(found, self.place.problems(found.facts)) if not found.broken and command else found

    def look(self) -> dict[str, Any]:
        """Executes nothing. The place tells about itself, and anything that is missing in that is a refusal."""
        found = self.once({"keep": b""}, ())
        wrong = [found.broken] if found.broken else self.place.problems(found.facts)
        if wrong:
            raise NotPermitted(f"{self.rule.name} does not isolate: {'; '.join(wrong)}. Nothing was executed")
        return {**self.place.about, "limits": {k: getattr(self.rule, k) for k in LIMITS}, "seen": [list(y) for y in found.facts.rows if y[0] != "end"]}

    def example(self, plan: x.Plan) -> tuple[x.Verdict, list[dict[str, Any]]]:
        example, rows, controls = plan.example, [], {}

        def go(files: Any) -> tuple[x.Attempt, list[str]]:
            found = self.once(x.bundled(files, example.expect), example.run)
            return found, [] if found.broken else x.unmet(example.expect, plan.printed, found)
        written, problems = go(plan.files)
        rows.append({"id": "as written", **x.kept(written), "unmet": problems})
        if not written.broken and not problems:  # Otherwise a mistake more would tell nothing.
            for control in example.controls:
                found, missed = go(x.changed(example, plan.sample, plan.files, control))
                controls[control.id] = (found, missed, control.because)
                rows.append({"id": control.id, **x.kept(found), "unmet": missed})
        return x.verdict(written, problems, controls), rows


def run(config: Path, idents: Iterable[str] = (), *, permissions: Path | None, place: str | None = None, receipts: Path | None = None, state_dir: Path | None = None, actor: str = "operator", clock: Clock = system_clock) -> Outcome:
    """Execute examples as they stand in the last captures. Every result is recorded, also that nothing can be said."""
    project = load_project(config, state_dir=state_dir, permissions=permissions)
    if project.permissions is None:
        raise NotPermitted("no example is executed without a permission. Name a permission file with --permissions, it lies outside of the project")
    rule = project.permissions.to_execute(place, clock())
    idents = list(idents)
    chosen = _chosen(project, idents or [e.id for e in project.examples if e.id in rule.examples])
    if receipts is not None:
        outside(project, receipts.parent)
    rows, removed = [], []
    with open_store(project, readonly=False, clock=clock) as store:
        plans = [_planned(store, e) for e in chosen]
        for plan in plans:
            _permitted(rule, plan)
        work = store.start_run("example", digest([rule.name, [p.digest for p in plans]]), owner=actor)
        with place_for(rule, workspace_of(project)) as spot:
            runner = _Runner(spot, rule, lambda: work.advance(len(rows), {"executed": len(rows)}))
            for name in spot.leftovers():
                if left := spot.clean(name):
                    raise Conflict(f"{left}. An earlier run left it behind")
                removed.append(name)
            isolation = runner.look()
            for plan in plans:
                try:
                    verdict, attempts = runner.example(plan)
                except Cancelled:
                    work.finish("cancelled", {"executed": len(rows)})
                    raise Cancelled(f"stopped after {count(len(rows), 'example')}. Their results are kept, and nothing is left behind") from None
                rows.append(_record(store, plan, verdict, attempts, isolation, rule, project.permissions.digest, work.id, actor))
            folder = spot.folder
        if folder.exists():
            raise Conflict(f"{folder} could not be removed")
        work.finish("completed", {"executed": len(rows)})
        written = [store.get(y["receipt"]) for y in rows]
    if receipts is not None:
        write_atomic(receipts, (canonical(_file(written)) + "\n").encode("utf-8"))
    totals = {k: sum(y["outcome"] == k for y in rows) for k in TOLD}
    lines = []
    for row in rows:
        lines += [f"{TOLD[row['outcome']]:12}  {row['id']}  {row['place']}", f"  {row['reason']}"]
    lines += ["", f"{count(runner.places, 'place')} made and removed, with {rule.isolation}. {_limits(rule)}", *([f"Also removed {count(len(removed), 'place')} that an earlier run left behind"] if removed else [])]
    result = {"examples": rows, "totals": totals, "isolation": isolation, "places": runner.places, "left_behind": 0, "removed": removed}
    status = "findings" if totals["failed"] else "incomplete" if totals["error"] else "ok"
    return Outcome("example run", result, lines, status, artifacts=[str(receipts)] if receipts else [])


def _record(store: Store, plan: x.Plan, verdict: x.Verdict, attempts: list[dict[str, Any]], isolation: dict[str, Any], rule: Execution, permission: str, work: str, actor: str) -> dict[str, Any]:
    example, now = plan.example, utc_text(store.clock())
    revisions = {k: store.get(v).revision for k, v in plan.snapshots.items()}
    document = {"format": "kazproof-example", "schema": 1, "example": example.id, "digest": plan.digest, "outcome": verdict.outcome, "reason": verdict.reason, "page": {"source": example.source, "path": example.path, "line": plan.line},
                "sources": {k: {"snapshot": v, "revision": revisions[k]} for k, v in plan.snapshots.items()}, "files": [{"path": k, "digest": digest_bytes(v)} for k, v in sorted(plan.files.items())], "run": list(example.run),
                "expect": plain(example.expect), "printed": plan.printed, "controls": plain(example.controls), "isolation": isolation, "attempts": attempts, "permission": permission, "place": rule.name, "work": work}
    receipt = r.Receipt(id=r.make_id("receipt", "example", example.id), rev=1, project=store.project, name=f"example.{example.id}", method=METHOD, outcome=verdict.outcome, performed_at=now,
                        revision=", ".join(f"{k}@{v}" for k, v in sorted(revisions.items()) if v) or None, environment=f"{isolation['kind']}, {isolation.get('image_id') or isolation.get('version')}",
                        artifact=store.blobs.put(canonical(document).encode("utf-8")), limitations=("Executed without a network and with prepared files. Another environment can behave differently.",))
    with store.change("example", actor=actor, reason=f"Executed {example.id}") as change:
        saved = change.save(receipt, again=True)
    return {"id": example.id, "place": f"{example.source}/{example.path}:{plan.line}", "outcome": verdict.outcome, "reason": verdict.reason, "digest": plan.digest, "receipt": saved.id, "attempts": attempts}


def _file(receipts: Iterable[r.Receipt]) -> dict[str, Any]:
    """In the form that a source for recorded runs can hold."""
    return {"format": "kazproof.receipts", "schema": 1, "receipts": [{"name": y.name, "method": y.method, "outcome": y.outcome, "performed_at": y.performed_at, **{k: v for k in ("revision", "environment") if (v := getattr(y, k))},
                                                                     "limitations": list(y.limitations)} for y in receipts]}
