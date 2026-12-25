"""Work that takes long, one piece after the other, with a sign of life and a way to stop it."""
from __future__ import annotations

from collections import OrderedDict, deque
from collections.abc import Callable
from dataclasses import dataclass, field
import secrets
import threading
import time
from typing import Any

from ...app.outcome import Outcome
from ...app.waiting import stoppable, telling
from ...domain.errors import Cancelled, Conflict, KazProofError, NotFound
from ...storage import store

WAITING, KEPT = 16, 100
RESULTS = 20  # So many of the last results are held. A result of a large project takes many megabytes.


@dataclass
class Job:
    ident: str
    title: str
    work: Callable[[], Any]
    label: str = ""  # what the page called it, in the language of the person
    place: str = ""  # address of the page that began it
    project: str = ""
    state: str = "waiting"
    began: float = 0.0
    ended: float = 0.0
    steps: int = 0
    last: str = ""
    now: bool = False  # whether `last` says what is done now, or what was stored last
    done: int | None = None
    whole: int | None = None
    result: Any = None
    forgotten: bool = False
    error: str = ""
    code: int = 0
    stop: threading.Event = field(default_factory=threading.Event)

    def brief(self) -> dict[str, Any]:
        """Everything but the result."""
        seconds = (self.ended or time.monotonic()) - self.began if self.began else 0.0
        told: dict[str, Any] = {"id": self.ident, "title": self.title, "label": self.label, "place": self.place, "project": self.project, "state": self.state, "seconds": round(seconds, 1),
                                "steps": self.steps, "last": self.last, "now": self.now, "done": self.done, "whole": self.whole, "stopping": self.stop.is_set() and not self.ended}
        if self.error:
            told |= {"error": self.error, "code": self.code}
        return told

    def told(self) -> dict[str, Any]:
        told = self.brief()
        if told["state"] == "done":
            told |= {"result": None, "code": self.code, "forgotten": True} if self.forgotten else shown(self.result)
        return told


def shown(result: Any) -> dict[str, Any]:
    """An outcome with its lines for a person, or a plain object."""
    if isinstance(result, Outcome):
        return {"outcome": result.envelope(), "lines": list(result.lines), "code": result.exit_code}
    return {"result": result, "code": 0}


def failure(error: BaseException) -> tuple[str, int]:
    """A sentence and the exit code that the console would give."""
    if isinstance(error, KazProofError):
        return str(error), error.exit_code
    if isinstance(error, OSError):
        return f"{error.strerror or error}", 2
    return f"internal failure, {type(error).__name__}: {error}", 4


class Jobs:
    """One worker, because a workspace takes one writer at a time. Reading goes on beside it."""

    def __init__(self) -> None:
        self.change = threading.Condition()
        self.queue: deque[Job] = deque()
        self.jobs: OrderedDict[str, Job] = OrderedDict()
        self.current: Job | None = None
        self.closed = False
        self.worker = threading.Thread(target=self._work, name="kazproof-jobs", daemon=True)
        self.worker.start()

    def _step(self, reason: str) -> None:
        """Called after a step was stored. This is the moment at which nothing is lost by ending."""
        job = self.current
        if job is None or threading.current_thread() is not self.worker:
            return
        job.steps, job.last, job.done, job.whole, job.now = job.steps + 1, reason, None, None, False
        if job.stop.is_set():
            raise Cancelled("stopped, everything that was stored until now is kept")

    def tell(self, text: str, done: int | None = None, whole: int | None = None) -> None:
        """What the work does now, and how much of it is done if that is known. Only the work itself can say it."""
        job = self.current
        if job is not None and threading.current_thread() is self.worker:
            job.last, job.done, job.whole, job.now = text, done, whole, True

    def start(self, title: str, work: Callable[[], Any], *, label: str = "", place: str = "", project: str = "") -> Job:
        with self.change:
            if self.closed:
                raise Conflict("the window is closing")
            if len(self.queue) >= WAITING:
                raise Conflict(f"{WAITING} pieces of work wait already, wait until one of them has ended")
            job = Job(secrets.token_urlsafe(9), title, work, label, place, project)
            self.jobs[job.ident] = job
            for ident in [k for k, v in self.jobs.items() if v.ended][:max(0, len(self.jobs) - KEPT)]:
                del self.jobs[ident]
            self.queue.append(job)
            self.change.notify_all()
            return job

    def find(self, ident: str) -> Job:
        with self.change:
            if ident not in self.jobs:
                raise NotFound("this piece of work is not known any more")
            return self.jobs[ident]

    def every(self) -> list[dict[str, Any]]:
        """All known pieces of work without their results, the oldest first. A page that was loaded again finds its own among them."""
        with self.change:
            return [x.brief() for x in self.jobs.values()]

    @staticmethod
    def _drop(job: Job) -> None:
        job.stop.set()
        job.began = job.ended = time.monotonic()
        job.error, job.code = "stopped before it began", 130
        job.state = "stopped"

    def stop(self, ident: str) -> Job:
        job = self.find(ident)
        with self.change:
            job.stop.set()
            if job in self.queue:
                self.queue.remove(job)
                self._drop(job)
        return job

    def busy(self) -> bool:
        with self.change:
            return bool(self.queue or self.current)

    def _work(self) -> None:
        while True:
            with self.change:
                while not self.queue:
                    if self.closed:
                        return
                    self.change.wait()
                job = self.current = self.queue.popleft()
                job.state, job.began = "running", time.monotonic()
            state, error, code, result = "done", "", 0, None
            store.LISTENERS.append(self._step)  # Only while work runs, so that a window which nobody closed hears nothing of others.
            try:
                with stoppable(job.stop.is_set), telling(self.tell):
                    result = job.work()
                code = shown(result)["code"]
            except (Cancelled, KeyboardInterrupt) as problem:
                state, error, code = "stopped", str(problem) or "stopped", 130
            except BaseException as problem:  # noqa: BLE001 - any other failure is a defect and must never look like a pass, nor end the worker
                state, (error, code) = "failed", failure(problem)
            finally:
                store.LISTENERS.remove(self._step)
            with self.change:
                job.work = _nothing  # It holds what the request brought.
                job.result, job.error, job.code, job.ended, job.state = result, error, code, time.monotonic(), state
                for old in [x for x in self.jobs.values() if x.state == "done" and not x.forgotten][:-RESULTS]:
                    old.result, old.forgotten = None, True
                self.current = None
                self.change.notify_all()

    def close(self, wait: float = 5.0) -> bool:
        """Whether all work has ended. What waits never begins, and what runs ends after its next stored step."""
        with self.change:
            self.closed = True
            while self.queue:
                self._drop(self.queue.popleft())
            if self.current:
                self.current.stop.set()
            self.change.notify_all()
        self.worker.join(wait)
        return not self.worker.is_alive()


def _nothing() -> None:
    return None
