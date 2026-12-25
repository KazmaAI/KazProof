"""What long work does now, how much of it is done, and whether somebody wants it to end. Any part of the program can say and ask it. Without an interface that listens, nothing happens."""
from __future__ import annotations

from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from contextvars import ContextVar
from typing import TypeVar

from .errors import Cancelled

ENDED = "stopped, everything that was stored until now is kept"
T = TypeVar("T")
_STOP: ContextVar[Callable[[], bool]] = ContextVar("stop", default=lambda: False)
_TELL: ContextVar[Callable[[str, int, int], None]] = ContextVar("tell", default=lambda text, done, whole: None)


def stopped() -> bool:
    """Whether an interface wants the work of this thread to end. It is asked where nothing is lost by ending."""
    return _STOP.get()()


def go_on() -> None:
    """Asked before each step that may take long. It ends the work if an interface wants that."""
    if stopped():
        raise Cancelled(ENDED)


def each(items: Sequence[T], text: str, done: int = 0, whole: int = 0) -> Iterator[T]:
    """These pieces, one after the other, with `text` as what is done to them. An interface can end the work before each of them. What was not stored yet is done again then.
    Without `whole` they are all of them, and `done` were there before."""
    tell = _TELL.get()
    for number, item in enumerate(items, done):
        tell(text, number, whole or len(items))
        go_on()
        yield item


@contextmanager
def stoppable(stop: Callable[[], bool]) -> Iterator[None]:
    """Work inside the block ends at its next good moment after `stop` says so."""
    token = _STOP.set(stop)
    try:
        yield
    finally:
        _STOP.reset(token)


@contextmanager
def telling(tell: Callable[[str, int, int], None]) -> Iterator[None]:
    """`tell` hears what the work inside the block does now, and how much of it is done."""
    token = _TELL.set(tell)
    try:
        yield
    finally:
        _TELL.reset(token)
