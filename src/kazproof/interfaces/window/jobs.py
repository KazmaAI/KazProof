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
from ...app.waiting import stoppable
from ...domain.errors import Cancelled, Conflict, KazProofError, NotFound
from ...storage import store

WAITING, KEPT = 16, 100


@dataclass
class Job:
    ident: str
    title: str
    work: Callable[[], Any]
    state: str = "waiting"
    began: float = 0.0
    ended: float = 0.0
    steps: int = 0
    last: str = ""
    result: Any = None
    error: str = ""
    code: int = 0
    stop: threading.Event = field(default_factory=threading.Event)

    def told(self) -> dict[str, Any]:
        seconds = (self.ended or time.monotonic()) - self.began if self.began else 0.0
        told: dict[str, Any] = {"id": self.ident, "title": self.title, "state": self.state, "seconds": round(seconds, 1), "steps": self.steps, "last": self.last}
        if self.state == "done":
            told |= shown(self.result)
        if self.error:
            told |= {"error": self.error, "code": self.code}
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
        store.LISTENERS.append(self._step)
        self.worker.start()

    def _step(self, reason: str) -> None:
        """Called after a step was stored. This is the moment at which nothing is lost by ending."""
        job = self.current
        if job is None or threading.current_thread() is not self.worker:
            return
        job.steps, job.last = job.steps + 1, reason
        if job.stop.is_set():
            raise Cancelled("stopped, everything that was stored until now is kept")

    def start(self, title: str, work: Callable[[], Any]) -> Job:
        with self.change:
            if self.closed:
                raise Conflict("the window is closing")
            if len(self.queue) >= WAITING:
                raise Conflict(f"{WAITING} pieces of work wait already, wait until one of them has ended")
            job = Job(secrets.token_urlsafe(9), title, work)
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

    def stop(self, ident: str) -> Job:
        job = self.find(ident)
        with self.change:
            job.stop.set()
            if job in self.queue:
                self.queue.remove(job)
                job.state, job.error, job.code = "stopped", "stopped before it began", 130
                job.began = job.ended = time.monotonic()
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
            try:
                with stoppable(job.stop.is_set):
                    result = job.work()
            except Cancelled as problem:
                state, error, code = "stopped", str(problem), 130
            except (Exception, SystemExit) as problem:  # Any other failure is a defect and must never look like a pass.
                state, (error, code) = "failed", failure(problem)
            with self.change:
                job.result, job.error, job.code, job.ended, job.state = result, error, code, time.monotonic(), state
                self.current = None
                self.change.notify_all()

    def close(self, wait: float = 5.0) -> None:
        with self.change:
            self.closed = True
            self.queue.clear()
            if self.current:
                self.current.stop.set()
            self.change.notify_all()
        self.worker.join(wait)
        if self._step in store.LISTENERS:
            store.LISTENERS.remove(self._step)
