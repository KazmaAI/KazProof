"""A sign of life for a person who waits at a terminal. Programs that read the output never get it."""
from __future__ import annotations

import sys
import threading
import time
from typing import Any

from ..app.outcome import printable
from ..app.waiting import telling
from ..storage import store

FIRST, LONGEST = 10.0, 60.0  # seconds until the first line, and between two later ones


class Progress:
    """Tells on the error output how long the work goes on and which step was stored last."""

    def __init__(self) -> None:
        self.done, self.steps, self.last, self.now = threading.Event(), 0, "", ""
        self.heard: Any = None
        self.worker: threading.Thread | None = None

    def step(self, reason: str) -> None:
        self.steps, self.last, self.now = self.steps + 1, reason, ""

    def tell(self, text: str, done: int, whole: int) -> None:
        self.now = f"{text}, {done} of {whole}"

    def _tell(self, began: float) -> None:
        pause = FIRST
        while not self.done.wait(pause):
            said = f", {self.steps} {'step' if self.steps == 1 else 'steps'} stored, the last one: {self.last}" if self.steps else ""
            now = f". Now: {self.now}" if self.now else ""
            try:
                print(printable(f"kazproof: working for {time.monotonic() - began:.0f} s{said}{now}"), file=sys.stderr, flush=True)
            except (OSError, ValueError):
                return  # Nobody listens any more. The work goes on.
            pause = min(pause * 2, LONGEST)

    def __enter__(self) -> Progress:
        if sys.stderr is not None and sys.stderr.isatty():
            store.LISTENERS.append(self.step)
            self.heard = telling(self.tell)
            self.heard.__enter__()
            self.worker = threading.Thread(target=self._tell, args=(time.monotonic(),), daemon=True)
            self.worker.start()
        return self

    def __exit__(self, *_: Any) -> None:
        if self.worker is not None:
            store.LISTENERS.remove(self.step)
            self.heard.__exit__(None, None, None)
            self.done.set()
            self.worker.join()
