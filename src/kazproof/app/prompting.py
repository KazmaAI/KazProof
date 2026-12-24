"""Prompts that a person gives to an agent of their choice: one to install KazProof, and one to work with it.

A prompt is made of the fixed sentences in `prompt_texts` and of paths that the person chose. A path is checked and then stands between
quotation marks. Nothing that was read in a project file, a document or an archive ever gets into it, also not the name of a project.
"""
from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
import hashlib
import os
from pathlib import Path
import re

from ..domain.errors import IntegrityError, InvalidInput
from ..domain.wire import loads
from ..project import load_project
from ..sources.files import is_link
from . import starting
from .outcome import Outcome
from .prompt_texts import SENTENCES

LANGUAGES = ("en", "ar")
TASKS = ("first", "explain", "earlier")
FOLDER, PACKAGE = "RELEASE-FOLDER", "PACKAGE"  # The marked places of the guide, for a person who has no KazProof yet.
ENV = "$HOME/kazproof-env"  # PowerShell and every shell of Linux and macOS know $HOME.
ACTOR = "agent"  # In the history, no person has run what an agent ran.
LONGEST = starting.LONGEST
SHOWN, NEXT = 20, 10  # findings in one list, and pieces of work, of which `next` shows no more
WHEEL = re.compile(r"kazproof-(\d{1,4}(?:\.\d{1,4}){1,3}(?:(?:a|b|rc)\d{1,4})?(?:\.dev\d{1,4})?)-py3-none-any\.whl")
SMALL = 1024 * 1024  # bytes of a file that describes a release
_ACTIVE = '"“”„‟$`\\'  # These end a quotation, or make a shell run what stands in it.


def named(path: Path) -> str:
    """The path between quotation marks, for a sentence and for a command. What could end the quotation, start something or deceive the reader is refused."""
    text = path.absolute().as_posix()
    if len(text) > LONGEST or not text.isprintable() or any(c in _ACTIVE for c in text) or re.search(r"%[^%]+%", text):
        raise InvalidInput(f"a path cannot stand in a prompt. It has more than {LONGEST} characters, or it holds a sign that is not visible, changes the direction of the text, or has a meaning in a terminal, such as a quotation mark, $ or `. Rename the folder or choose another one")
    return f'"{text}"'


# Installation --------------------------------------------------------------------------------

@dataclass(frozen=True)
class Release:
    folder: Path
    package: str
    version: str
    digest: str


def release(folder: Path) -> Release:
    """What lies in this folder. The checksum is taken from the package itself and has to be the one that both lists of the release name."""
    found = starting.reached(folder)
    if isinstance(found, starting.Obstacle):
        raise InvalidInput(str(found))
    named(found)
    wheels = [p.name for p in found.iterdir() if p.name.startswith("kazproof-") and p.name.endswith(".whl")]
    if len(wheels) != 1:
        raise InvalidInput(f"this folder holds {len(wheels) or 'no'} packages of KazProof, and a release has exactly one. Choose the folder with the files of one release")
    match = WHEEL.fullmatch(wheels[0])
    if match is None:
        raise InvalidInput("the package in this folder has no name of a release of KazProof")
    listed = {name: digest for digest, _, name in (line.partition("  ") for line in _text(found / "SHA256SUMS").splitlines())}
    about = loads(_text(found / "release.json"), "release.json")
    files = about.get("files") if isinstance(about, dict) else None
    told = files.get(wheels[0]) if isinstance(files, dict) else None
    with _plain(found / wheels[0]).open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    if not isinstance(told, dict) or not digest == listed.get(wheels[0]) == told.get("sha256") or about.get("version") != match[1]:
        raise IntegrityError("the package does not fit the checksums of its release. Do not install it, and get the files again")
    return Release(found, wheels[0], match[1], digest)


def _plain(path: Path) -> Path:
    if not path.is_file() or is_link(path.lstat()):
        raise InvalidInput(f"this folder holds no file {path.name}. Choose the folder with all files of the release")
    return path


def _text(path: Path) -> str:
    if _plain(path).stat().st_size > SMALL:
        raise InvalidInput(f"{path.name} is too large for a list of the release")
    try:
        return path.read_text(encoding="utf-8")
    except UnicodeDecodeError as error:
        raise InvalidInput(f"{path.name} is no text") from error


def install(folder: Path | None = None, *, language: str = "en", windows: bool = os.name == "nt") -> Outcome:
    """With a folder for this computer. Without one the prompt has marked places, and it holds the commands of every system."""
    say, held = _sayer(language), release(folder) if folder else None
    where, package = (named(held.folder), held.package) if held else (f'"{FOLDER}"', PACKAGE)
    file = named(held.folder / held.package) if held else f'"{FOLDER}/{PACKAGE}"'
    lines = [say("install"), "", say("install.about"), say("language"), "", say("names"), "", say("names.about"), "", say("install.folder", folder=where)]
    if held:
        lines += [say("install.package", package=f'"{package}"'), say("install.sum", sum=held.digest), say("install.version", version=held.version)]
    else:
        lines += [say("install.open.folder", folder=FOLDER), say("install.open.package", package=PACKAGE), say("install.open.sum")]
    lines += ["", say("borders"), "", *map(say, ("install.only", "install.nothing", "install.rights", "install.place", "install.data", "install.other")), "", say("steps"), ""]
    systems = (windows,) if held else (True, False)
    for system in systems:
        lines += [say("install.windows" if system else "install.posix"), "", *_steps(say, file, system), ""]
    lines += [say("install.end"), "", say("install.tell"), say("install.remove"), "", say("install.start"), ""]
    lines += [_line(f"{_program(system)} app --window") for system in systems]
    lines += ["", say("install.wait")]
    return _told("install", language, lines, {"version": held.version, "package": held.package, "sha256": held.digest} if held else {})


def _program(windows: bool) -> str:
    return f'& "{ENV}/Scripts/kazproof.exe"' if windows else f'"{ENV}/bin/kazproof"'


def _steps(say, file: str, windows: bool) -> list[str]:
    program, python = _program(windows), f'& "{ENV}/Scripts/python.exe"' if windows else f'"{ENV}/bin/python"'
    system = "windows" if windows else "posix"
    return [
        say("install.python"), _line("py -3 --version" if windows else "python3 --version"), say(f"install.python.{system}"),
        say("install.compare"), _line(f"(Get-FileHash -Algorithm SHA256 -LiteralPath {file}).Hash" if windows else f"sha256sum {file}"), *([] if windows else [say("install.compare.posix")]),
        say("install.there"), _line(f'Test-Path -LiteralPath "{ENV}"' if windows else f'test -e "{ENV}" && echo True || echo False'),
        say("install.make"), _line(f'{"py -3" if windows else "python3"} -m venv "{ENV}"'), _line(f"{python} -m pip install --no-index --no-deps {file}"),
        say("install.prove"), _line(f"{program} --version"), _line(f'{program} new "{ENV}/example" --example --actor {ACTOR}'), _line(f'{program} doctor "{ENV}/example/project.toml"'),
    ]


# Work ----------------------------------------------------------------------------------------

def work(project: Path | None = None, *, task: str = "first", documents: Sequence[Path] = (), deciding: Sequence[Path] = (), languages: Sequence[str] = (), place: Path | None = None,
         earlier: Path | None = None, permissions: Path | None = None, program: Path | None = None, language: str = "en") -> Outcome:
    """For a project that exists, or for folders that get a new one in `place`. `program` is the Python that runs KazProof here."""
    say = _sayer(language)
    if task not in TASKS:
        raise InvalidInput(f"unknown task, there are {', '.join(TASKS)}")
    if (project is None) == (not documents):
        raise InvalidInput("name a project file, or folders with --documents")
    if (earlier is None) == (task == "earlier"):
        raise InvalidInput("name the earlier audit with --earlier" if earlier is None else "--earlier belongs to --task earlier")
    if project is not None:
        if deciding or languages or place:
            raise InvalidInput("--decided-by, --language and --place belong to folders with --documents. This project has its own")
        outside = [s.id for s in load_project(project, permissions=permissions).sources if s.elsewhere]
        permissions = permissions if task != "explain" else None
        if outside and permissions is None and task != "explain":
            raise InvalidInput("documents of this project lie outside of it. Name the permission file that says where, with --permissions")
        config, making = project.absolute(), []
    else:
        config, making = _new(task, documents, deciding, languages, place, permissions)
    archive = _archive(earlier) if earlier else None
    lines = [say(f"work.{task}"), "", say(f"work.{task}.about"), say("work.about"), say("language"), "", say("names"), "", say("names.about"), ""]
    lines += [say("work.project", path=named(config))]
    lines += [say("work.documents", path=named(x)) for x in documents] + [say("work.deciding", path=named(x)) for x in deciding]
    lines += [say("work.place", path=named(config.parent))] if making else []
    lines += [say("work.archive", path=named(archive))] if archive else []
    lines += [say("work.permissions", path=named(permissions))] if permissions else []
    lines += ["", say("borders"), "", *map(say, ("work.read", "work.commands", "work.untouched", "work.data", "work.permit.none" if permissions is None else "work.permit.new" if making else "work.permit.old", "work.nothing", "work.gaps", "work.codes", "work.other"))]
    lines += ["", say("steps"), "", *_numbered(say, _work(task, named(config), making, named(archive) if archive else "", f" --permissions {named(permissions)}" if permissions else "", len(documents) == 1, len(deciding) == 1))]
    lines += ["", say("work.program", program=f"{named(program)} -m kazproof") if program else say("work.unknown"), say("work.more"), "", _line("kazproof --help"), _line("kazproof agent skill --output SKILL-FOLDER"), "", say("work.skill")]
    lines += ["", say("hand"), "", *([say("hand.old")] if archive else []), *map(say, ("hand.findings", "hand.gaps", "hand.decisions")), "", say("hand.window"), "", _line(f"kazproof app --window {named(config)}"), "", say("hand.address")]
    return _told("work", language, lines, {"task": task, "permissions": permissions is not None})


def _new(task: str, documents: Sequence[Path], deciding: Sequence[Path], languages: Sequence[str], place: Path | None, permissions: Path | None) -> tuple[Path, list[str]]:
    """The program itself says whether it would make this project. Nothing is written."""
    if task == "explain":
        raise InvalidInput("only a project that was checked can be explained. Name its project file")
    if place is None or permissions is None:
        raise InvalidInput("name the new folder for the check with --place" if place is None else "name a new permission file with --permissions")
    place, permissions = place.absolute(), permissions.absolute()
    starting.prepare(place, languages=tuple(languages), documents=[starting.Place(x) for x in documents], deciding=[starting.Place(x) for x in deciding], permissions=permissions, dry_run=True)
    words = ["kazproof new", named(place), *(f"--documents {named(x)}" for x in documents), *(f"--decided-by {named(x)}" for x in deciding),
             *(f"--language {x}" for x in languages), f"--permissions {named(permissions)}", f"--actor {ACTOR}"]
    return place / starting.FILE, [" ".join(words)]


def _archive(path: Path) -> Path:
    """An earlier audit is a folder or a ZIP file on this computer. It is not opened here."""
    found = starting.reached(path)
    if isinstance(found, Path):
        return found
    if found.kind == "file" and path.suffix.lower() == ".zip":
        return path.absolute()
    raise InvalidInput("the earlier audit is a folder or a ZIP file on this computer" if found.kind == "file" else str(found))


def _work(task: str, project: str, making: Sequence[str], archive: str, allowed: str, documents: bool, deciding: bool) -> list[tuple[str, list[str], str]]:
    """Each step: its sentence, its commands and a remark."""
    actor = f" --actor {ACTOR}"
    begin = ("do.new", list(making), "") if making else ("do.init", [f"kazproof init {project}{actor}"], "")
    check = [f"kazproof compare {project}{allowed}{actor}", f"kazproof audit {project}{allowed}{actor}"]
    look = ("do.look", [f"kazproof status {project}", f"kazproof next {project} --limit {NEXT}", f"kazproof review search {project} --limit {SHOWN}"], "")
    why = ("do.why", [f"kazproof explain {project} ID"], "")
    unread = ("do.unread", [f"kazproof documents {project}"], "")
    if task == "explain":
        return [look, why, unread]
    if task == "first":
        return [begin, ("do.check", check, ""), look, why, unread]
    maps = (" --map documents=documents" if making and documents else "") + (" --map evidence=governing" if making and deciding else "")  # With several folders, only the trial run can tell.
    bring = f"kazproof import {project} {archive}{maps}"
    return [begin, ("do.try", [f"{bring} --dry-run --json", f"kazproof sources {project}"], "do.map"), ("do.ask", [], ""), ("do.import", [f"{bring}{actor}", *check], ""),
            ("do.became", [f"kazproof review search {project} --kind finding --state all --limit {SHOWN}", f"kazproof explain {project} ID"], ""), look, unread]


# Both ----------------------------------------------------------------------------------------

def _sayer(language: str):
    if language not in LANGUAGES:
        raise InvalidInput(f"a prompt is written in {' or '.join(LANGUAGES)}")
    return lambda name, **values: SENTENCES[name][LANGUAGES.index(language)].format(**values)


def _line(command: str) -> str:
    return f"    {command}"


def _numbered(say, steps: Iterable[tuple[str, list[str], str]]) -> list[str]:
    return [line for n, (text, commands, remark) in enumerate(steps, 1) for line in (f"{n}. {say(text)}", *map(_line, commands), *([say(remark)] if remark else []))]


def _told(kind: str, language: str, lines: list[str], more: dict[str, object]) -> Outcome:
    return Outcome("agent prompt", {"prompt": kind, "language": language, "text": "\n".join(lines), **more}, lines)
