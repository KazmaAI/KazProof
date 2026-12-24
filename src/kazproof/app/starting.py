"""A folder for a first check, so that nobody has to write a project file from nothing."""
from __future__ import annotations

from pathlib import Path
import re

from ..domain.errors import InvalidInput
from ..domain.wire import canonical, utc_text
from ..project import parse_project
from ..storage.store import Clock, system_clock
from . import workspace
from .outcome import Outcome, quoted

FILE = "project.toml"
HEAD = """# What is checked, and against what. docs/FORMATS.md explains every key.
schema = 1
project = {name}
languages = {languages}

# Everything is evaluated for this time. Add --as-of now to a command to use the present instead.
as_of = {moment}

# The documents to check. They are only read, never changed.
[[sources]]
id = "documents"
kind = "files"
root = "documents"
role = "publication"
{places}"""
GOVERNING = """
# The documents that decide what is right, such as a policy or a contract.
[[sources]]
id = "governing"
kind = "files"
root = "governing"
role = "obligation"
approval = "approved"
{places}
[[rules]]
id = "governing"
question = "obligation"
within = "all"
authority = ["governing"]
targets = ["documents"]
require_approval = true
"""
TERMS = """
# Your own words in each language, so that a sentence finds its counterpart in another one. Common words are known already.
# [[terms]]
# id = "parcel"
# names = {{ {names} }}
"""
SAMPLES = {"en": '["parcel", "parcels"]', "ar": '["طرد", "طرود"]'}


def prepare(folder: Path, *, name: str | None = None, languages: tuple[str, ...] = (), governing: bool = False, actor: str = "operator", clock: Clock = system_clock) -> Outcome:
    """Make the folder with its project file, a place for the documents and an empty workspace."""
    place = folder.absolute()
    if place.is_file() or place.is_dir() and any(place.iterdir()):
        raise InvalidInput(f"{folder.name} already holds something, name a new folder")
    if name is None:
        name = re.sub(r"[^A-Za-z0-9]+", "-", place.name).strip("-").lower()[:128] or "check"
    more = languages[1:]
    places = "# Pages are in the first language. These are in another one.\nlocales = { " + ", ".join(f'{x} = ["**/{x}/**", "**/*.{x}.*"]' for x in more) + " }\n" if more else ""
    names = ", ".join(x + " = " + SAMPLES.get(x, '["…"]') for x in languages)
    text = (HEAD + (GOVERNING if governing else "") + (TERMS if more else "")).format(name=canonical(name), languages=canonical(list(languages or ("en",))), moment=canonical(utc_text(clock())), places=places, names=names)
    project = parse_project(text.encode("utf-8"), place)  # A wrong name or language is refused before anything is made.
    for source in project.sources:
        source.root.mkdir(parents=True)
        for language in more:
            (source.root / language).mkdir()
    (place / FILE).write_text(text, encoding="utf-8", newline="\n")
    workspace.init(place / FILE, actor=actor, clock=clock)
    lines = [f"Made {folder.name} with a project file and a folder for the documents.", "", f"1. Copy the documents to check into {folder / 'documents'}"]
    if governing:
        lines.append(f"   and those that decide what is right into {folder / 'governing'}")
    if more:
        lines.append(f"   Those in {' and '.join(more)} belong into {'the folder' if len(more) == 1 else 'folders'} of that name inside. Everything else counts as {languages[0]}")
    lines += ["2. Compare what they say:", f"   {_command('compare', folder)}", "3. Evaluate it:", f"   {_command('audit', folder)}", "4. See the result in your browser:", f"   {_command('dashboard', folder)} --open"]
    return Outcome("new", {"project": project.project, "folder": folder.name, "sources": [s.id for s in project.sources]}, lines)


def _command(name: str, folder: Path) -> str:
    return f"kazproof {name} {quoted(folder / FILE)}"
