"""What the page can ask for. Each area is one module with a tuple `ACTIONS`."""
from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any

from ....app.outcome import Outcome
from ....assist import shape
from ....domain.errors import InvalidInput

if TYPE_CHECKING:
    from ..home import Home


@dataclass
class Context:
    """What an action may use. `execute` runs the words of a console command, so the window and the console give the same result."""

    home: Home
    execute: Callable[[list[str]], Outcome]
    offer: Callable[[Path, str], str]  # makes a file readable for the page and returns the token of its address
    project: Path | None = None
    tell: Callable[..., None] = lambda text, done=None, whole=None: None  # says what started work does now: `context.tell("Reading b.md", 2, 7)`

    @property
    def config(self) -> Path:
        if self.project is None:
            raise InvalidInput("open a project first")
        return self.project

    @property
    def actor(self) -> str:
        return self.home.person or "operator"

    def run(self, *words: str) -> Outcome:
        """A console command. `PROJECT` stands where the console names the project file. Give what a person wrote with `option` or `name`, never bare."""
        return self.execute(list(words))


@dataclass(frozen=True)
class Action:
    name: str
    about: str
    properties: Mapping[str, Any]
    call: Callable[[Context, Mapping[str, Any]], Outcome | Mapping[str, Any]]
    needs: tuple[str, ...] = ()
    long: bool = field(default=False)  # it writes or takes long, so it is a job with progress

    @property
    def schema(self) -> dict[str, Any]:
        return {"type": "object", "properties": dict(self.properties), "additionalProperties": False, "required": list(self.needs)}

    def check(self, given: Any) -> None:
        if problem := shape.problem(given, self.schema, "the request"):
            raise InvalidInput(problem)


PROJECT = "\0project"  # no path can hold this character


def option(flag: str, value: Any) -> str:
    """One word, so that a text which begins with a dash stays a text."""
    return f"{flag}={value}"


def name(value: str) -> str:
    """An ID or a name as a word of its own. It could otherwise be read as an option."""
    if not value.strip() or value.startswith("-") or "\0" in value:
        raise InvalidInput(f"{value!r} is no name")
    return value


def words(text: str) -> dict[str, Any]:
    return {"type": "string", "description": text}


IDENT = {"project": words("ID of the open project")}  # every action for a project has it


def every() -> dict[str, Action]:
    from . import agents, approve, core, correct, judge, needs, reports, results, review, start, windows
    found: dict[str, Action] = {}
    for area in (core, start, needs, results, review, correct, approve, reports, windows, agents, judge):
        for action in area.ACTIONS:
            if action.name in found:
                raise ValueError(f"two actions are called {action.name}")
            found[action.name] = action
    return found
