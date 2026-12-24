"""How KazProof came to this computer, and what starts it. For `kazproof setup` in the console and for the page of the window."""
from __future__ import annotations

from collections.abc import Callable
from importlib import metadata
from pathlib import Path
import sys

from ... import __version__
from ...app.outcome import Outcome, quoted
from ...domain.errors import InvalidInput
from . import computer, setup

WHAT = {"start-menu": "menu", "desktop": "desktop", "command": "command"}  # the words of the console and the parts of the setup
NAMES = {"start-menu": "the Start menu", "desktop": "the desktop", "command": "the command kazproof"}
WAYS = {setup.SETUP: "with the setup file", setup.PIP: "with pip", setup.SOURCE: "not at all, it runs from a folder"}


def show() -> Outcome:
    here = computer.here()
    found = setup.state(here)
    at = setup.Layout(here)
    places = {"start-menu": str(at.links["menu"]), "desktop": str(at.links["desktop"]), "command": str(at.bin)} if here.windows else {}
    parts = {word: found["parts"][part] for word, part in WHAT.items()}
    away = f"{quoted(Path(sys.executable))} -m pip uninstall kazproof" if found["way"] == setup.PIP else ""
    result = {"version": __version__, "installed": found["way"], "windows": here.windows, "python": found["python"], "folder": found["folder"], "settings": found["settings"],
              "parts": parts, "places": places, "command": found["found"], "another": found["another"], "removal": away}
    lines = [f"KazProof {__version__}, installed {WAYS[found['way']]}", f"Program   {found['folder']}", f"Settings  {found['settings']}", f"Python    {found['python']}"]
    lines += [f"{'Yes' if there else 'No ':<3}  {NAMES[word]}" for word, there in parts.items()] if here.windows else ["Start it with: kazproof app --window"]
    lines += [f"The command kazproof starts another KazProof: {found['found']}"] if found["another"] else []
    lines += [f"Remove it with: {away}"] if away else ["Remove it in Installed apps of the Windows settings"] if found["way"] == setup.SETUP else []
    return Outcome("setup show", result, lines)


def python() -> Path | None:
    """The Python that runs an installed KazProof with `-m kazproof`, or None if this one runs from a folder. The one without a console would show nobody what a command says."""
    try:
        there = Path(str(metadata.distribution("kazproof").locate_file("kazproof"))).resolve()
    except metadata.PackageNotFoundError:
        return None
    here = Path(sys.executable)
    if there != Path(__file__).resolve().parents[2] or not here.is_file():
        return None
    return here.with_name("python.exe") if here.name.lower() == "pythonw.exe" else here


def add(what: str) -> Outcome:
    _change(setup.attach, what)
    return _told("setup add", what, f"Added: {NAMES[what]}")


def remove(what: str) -> Outcome:
    _change(setup.detach, what)
    return _told("setup remove", what, f"Removed: {NAMES[what]}")


def _change(act: Callable[[computer.Computer, str], None], what: str) -> None:
    try:
        act(computer.here(), WHAT[what])
    except setup.Refused as problem:
        raise InvalidInput(str(problem)) from problem


def _told(command: str, what: str, line: str) -> Outcome:
    """What was found afterwards, not what was hoped."""
    now = show().result
    there = now["parts"][what]
    return Outcome(command, {**now, "what": what, "there": there}, [line if there == (command == "setup add") else f"KazProof looked, and this did not change: {NAMES[what]}"], status="ok" if there == (command == "setup add") else "findings")
