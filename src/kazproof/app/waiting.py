"""Wait for work that an interrupt cannot end by itself."""
from __future__ import annotations

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar
import threading
from typing import Any

NAP = 0.1
_STOP: ContextVar[Callable[[], bool]] = ContextVar("stop", default=lambda: False)


def stopped() -> bool:
    """Whether an interface wants the work of this thread to end. It is asked where nothing is lost by ending."""
    return _STOP.get()()


@contextmanager
def stoppable(stop: Callable[[], bool]) -> Iterator[None]:
    """Work inside the block ends at its next good moment after `stop` says so."""
    token = _STOP.set(stop)
    try:
        yield
    finally:
        _STOP.reset(token)


def attend(work: Callable[[], Any], stop: Callable[[], None], *, ending: float, cancelled: Callable[[], bool] = lambda: False) -> tuple[Any, bool]:
    """What came, or the exception that ended it, and whether the operator stopped it. The work goes on in a thread, so that an interrupt is seen while it is silent.

    `ending` are the seconds that the work gets after it was told to stop. Nothing came if it needs more.
    """
    box: list[Any] = []

    def go() -> None:
        try:
            box.append(work())
        except BaseException as error:  # noqa: BLE001 - given to the thread that waits
            box.append(error)
    worker = threading.Thread(target=go, daemon=True)
    worker.start()
    try:
        while worker.is_alive():
            worker.join(NAP)
            if cancelled():
                raise KeyboardInterrupt
    except KeyboardInterrupt:
        stop()
        worker.join(ending)
        return (box[0] if box else None), True
    return box[0], False
