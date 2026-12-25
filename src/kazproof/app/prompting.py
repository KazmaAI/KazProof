"""Prompts that a person gives to an agent of their choice: one to install KazProof, and one to work with it.

A prompt is made of the fixed sentences in `prompt_texts` and of paths that the person chose. A path is checked and then stands between
quotation marks. Nothing that was read in a project file, a document or an archive ever gets into it, also not the name of a project.
"""
from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass, replace
import hashlib
import os
from pathlib import Path
import re

from ..domain.errors import Conflict, IntegrityError, InvalidInput
from ..domain.people import unseen
from ..domain.wire import loads
from ..project import Project, load_project
from ..sources import naming
from ..sources.files import is_link
from . import starting
from .following import evaluated
from .outcome import Outcome
from .prompt_texts import SENTENCES
from .workspace import made, open_store

LANGUAGES = ("en", "ar")
TASKS = ("first", "explain", "earlier", "judge")
FOLDER, PACKAGE = "RELEASE-FOLDER", "PACKAGE"  # The marked places of the guide, for a person who has no KazProof yet.
ENV = "$HOME/kazproof-env"  # PowerShell and every shell of Linux and macOS know $HOME.
ACTOR = "agent"  # In the history, no person has run what an agent ran.
LONGEST = starting.LONGEST
READS = ("status", "next", "review search", "review show", "explain", "documents", "statements", "read", "sources", "uses", "history", "judge status")  # what an agent may run besides its steps
WIDER = ("network", "sharing", "assistance", "execution", "recognition", "connections")  # what a permission file can allow besides reading folders
PACKAGE_FILE = "judge-package.txt"  # beside it, for a package that is too long for the output of a program
ANSWERS = "judge-answers.json"  # beside the project file, for the agent that judges
SHOWN, NEXT, PAIRS = 20, 10, 25  # findings in one list, and pieces of work, of which `next` shows no more
WHEEL = re.compile(r"kazproof-(\d{1,4}(?:\.\d{1,4}){1,3}(?:(?:a|b|rc)\d{1,4})?(?:\.dev\d{1,4})?)-py3-none-any\.whl")
SMALL = 1024 * 1024  # bytes of a file that describes a release
_BLANK = "\u2800"  # braille without a dot, which looks like a space
_ACTIVE = '"“”„‟$`\\'  # These end a quotation, or make a shell run what stands in it.


def named(path: Path) -> str:
    """The path between quotation marks, for a sentence and for a command. What could end the quotation, start something or deceive the reader is refused."""
    text = path.absolute().as_posix()
    if len(text) > LONGEST or not text.isprintable() or unseen(text) or _BLANK in text or any(c in _ACTIVE for c in text) or re.search(r"%[^%]+%", text):
        raise InvalidInput(f"a path cannot stand in a prompt. It has more than {LONGEST} characters, or it holds a sign that is not visible, changes the direction of the text, or has a meaning in a terminal, such as a quotation mark, $ or `. Rename the folder or choose another one")
    return f'"{text}"'


# Installation --------------------------------------------------------------------------------

@dataclass(frozen=True)
class Release:
    folder: Path
    package: str
    version: str
    digest: str

    def address(self) -> str:
        """The package as pip takes it with its checksum. Pip refuses a file that was changed since. Every sign with a meaning in a shell is encoded in it."""
        return f'"kazproof @ {(self.folder / self.package).as_uri()}#sha256={self.digest}"'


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
    lines = [say("install"), "", say("install.about"), say("language"), say("english"), "", say("names"), "", say("names.about"), "", say("install.folder"), *_fenced([where], 2)]
    if held:
        lines += [say("install.package", package=f'"{package}"'), say("install.sum", sum=held.digest), say("install.sum.about"), say("install.version", version=held.version)]
    else:
        lines += [say("install.open.folder", folder=FOLDER), say("install.open.package", package=PACKAGE), say("install.open.sum")]
    lines += ["", say("borders"), "", *map(say, ("install.only", "install.nothing", "install.rights", "install.place", "home", "install.data", "install.other")), "", say("steps"), ""]
    systems = (windows,) if held else (True, False)
    for system in systems:
        lines += [say("install.windows" if system else "install.posix"), "", *_steps(say, file, held.address() if held else file, system), ""]
    lines += [say("install.end"), "", say("install.tell"), say("install.remove"), *(say(f"install.settings.{'windows' if system else 'posix'}") for system in systems), "", say("install.start"), ""]
    lines += [x for system in systems for x in _fenced([f"{_program(system)} app --window"])]
    lines += ["", say("install.wait")]
    return _told("install", language, lines, {"version": held.version, "package": held.package, "sha256": held.digest} if held else {})


def _program(windows: bool) -> str:
    return f'& "{ENV}/Scripts/kazproof.exe"' if windows else f'"{ENV}/bin/kazproof"'


def _python(windows: bool) -> str:
    return f'"{ENV}/Scripts/python.exe"' if windows else f'"{ENV}/bin/python"'


def begun(python: Path | None, windows: bool = os.name == "nt") -> str:
    """How a command of KazProof begins on this computer."""
    return f"{'& ' if windows else ''}{named(python) if python else _python(windows)} -P -m kazproof"


def _steps(say, file: str, package: str, windows: bool) -> list[str]:
    """With -P, Python takes no module from the folder in which the agent happens to stand. With --isolated, pip follows no settings of this computer."""
    program, python = _program(windows), f"{'& ' if windows else ''}{_python(windows)}"
    system = "windows" if windows else "posix"
    return [
        say(f"install.look.{system}"), *_fenced(["py -0p", "py -3 --version"] if windows else ["python3 --version"], 3), say(f"install.python.{system}"), *([] if windows else [say("install.parts"), *_fenced(['python3 -P -c "import ensurepip"'], 3)]),
        say("install.compare"), *_fenced([f"(Get-FileHash -Algorithm SHA256 -LiteralPath {file}).Hash" if windows else f"sha256sum {file}"], 3), *([] if windows else [say("install.compare.posix")]),
        say("install.there"), *_fenced([f'Test-Path -LiteralPath "{ENV}"' if windows else f'test -e "{ENV}" && echo True || echo False'], 3),
        say("install.make"), *_fenced([f'{"py -3" if windows else "python3"} -P -m venv "{ENV}"', f"{python} -P -m pip install --isolated --no-index --no-deps {package}"], 3),
        say("install.prove"), *_fenced([f"{program} --version", f'{program} new "{ENV}/example" --example --actor {ACTOR}', f'{program} doctor "{ENV}/example/project.toml"'], 3),
    ]


# Work ----------------------------------------------------------------------------------------

def work(project: Path | None = None, *, task: str = "first", documents: Sequence[Path | starting.Place] = (), deciding: Sequence[Path | starting.Place] = (), languages: Sequence[str] = (), place: Path | None = None,
         earlier: Path | None = None, permissions: Path | None = None, program: Path | None = None, language: str = "en", windows: bool = os.name == "nt") -> Outcome:
    """For a project that exists, or for folders that get a new one in `place`. `program` is the Python that runs KazProof here. Without it, the prompt names the place where the other prompt installs it."""
    say = _sayer(language)
    if task not in TASKS:
        raise InvalidInput(f"unknown task, there are {', '.join(TASKS)}")
    if (project is None) == (not documents):
        raise InvalidInput("name a project file, or folders with --documents")
    if (earlier is None) == (task == "earlier"):
        raise InvalidInput("name the earlier audit with --earlier" if earlier is None else "--earlier belongs to --task earlier")
    documents, deciding = ([x if isinstance(x, starting.Place) else starting.Place(x) for x in all_] for all_ in (documents, deciding))
    known, more = None, ()
    if project is not None:
        if deciding or languages or place:
            raise InvalidInput("--decided-by, --language and --place belong to folders with --documents. This project has its own")
        known = load_project(project, permissions=permissions)
        outside = any(s.elsewhere for s in known.sources)
        if task in ("explain", "judge"):
            _checked(known)
            if task == "judge" and not known.judge:
                raise Conflict("the judge is off in this project, so rules and people decide. Switch it on first")
            permissions = permissions if outside and task == "explain" else None  # Only to see whether files outside of the project changed.
        more = [x for x in WIDER if permissions and getattr(known.permissions, x)]
        if outside and permissions is None and task not in ("explain", "judge"):
            raise InvalidInput("documents of this project lie outside of it. Name the permission file that says where, with --permissions")
        config, making = project.absolute(), []
    else:
        documents, deciding = _spoken(documents, languages), _spoken(deciding, languages)
        config, making = _new(task, documents, deciding, languages, place, permissions)
    run = begun(program, windows)
    archive = _archive(earlier) if earlier else None
    judge = task != "explain" and (known is None or known.judge)  # The agent has the last word after the rules, unless the person switched that off.
    answers = config.parent / ANSWERS
    lines = [say(f"work.{task}"), "", say(f"work.{task}.about"), say("work.about.judge" if judge else "work.about"), say("language"), say("english"), "", say("names"), "", say("names.about"), ""]
    names = [("project", config), *(("documents", x.path) for x in documents), *(("deciding", x.path) for x in deciding), *([("place", config.parent)] if making else []), *([("archive", archive)] if archive else []), *([("permissions", permissions)] if permissions else []), *([("answers", answers), ("package", config.parent / PACKAGE_FILE)] if judge else [])]
    lines += [x for name, path in names for x in (say(f"work.{name}"), *_fenced([named(path)], 2))]  # On a line of its own, a path keeps its order also in Arabic.
    reads = ("، " if language == "ar" else ", ").join(f"`{x}`" for x in READS)
    lines += ["", say("borders"), "", say("work.read.explain" if task == "explain" else "work.read.judge" if judge else "work.read"), say("work.commands.judge" if judge else "work.commands", reads=reads), *([] if task == "explain" else [say("work.actor")]), *map(say, ("home", "work.untouched", "work.data"))]
    lines += [say("work.permit.none" if permissions is None else "work.permit.new" if making else "work.permit.old"), *([say("work.permit.more", more=("، " if language == "ar" else ", ").join(say(f"permit.{x}") for x in more))] if more else [])]
    lines += [*map(say, ("work.nothing", "work.gaps", "work.codes", "work.other")), "", say("steps"), "", *([say("work.shell")] if windows else []), say("work.program"), "", *_numbered(say, _work(run, task, named(config), making, named(archive) if archive else "", f" --permissions {named(permissions)}" if permissions else "", len(documents) == 1, len(deciding) == 1, bool(known) and len(known.languages) > 1 and not known.translations and not known.apart, bool(making) and max(len(documents), len(deciding)) > 1 or bool(known) and len(known.sources) > 1, named(answers) if judge else ""))]
    lines += ["", say("work.more"), "", *_fenced([f"{run} --help"])]
    lines += ["", say("hand"), "", *([say("hand.old")] if archive else []), *([say("hand.judged")] if judge else []), *map(say, ("hand.findings", "hand.gaps")), *([] if known and (known.translations or known.apart) else [say("hand.versions")]), *([] if judge else [say("hand.agrees")]), say("hand.decisions")]
    lines += ["", say("hand.window"), "", *_fenced([f"{run} app --window {named(config)}"]), "", say("hand.address")]
    return _told("work", language, lines, {"task": task, "permissions": permissions is not None, "more": list(more)})


def _checked(project: Project) -> None:
    """There is something to explain. Looking changes nothing."""
    if made(project):
        with open_store(project) as store:
            if evaluated(store) is not None:
                return
    raise Conflict("this project was not checked yet, so there is nothing to explain. Choose the task first")


def _spoken(places: Sequence[starting.Place], languages: Sequence[str]) -> list[starting.Place]:
    """A folder such as `Arabic pages` tells its language, if nothing in it tells another one. Without that, all of it would be read in the main language and paired with nothing."""
    result = []
    for one in places:
        found = naming.language_of_folder(one.path.absolute().parts, languages) if not one.language and len(languages) > 1 else ""
        at = starting.reached(one.path) if found else None
        sure = isinstance(at, Path) and set(starting.counted(at)["languages"]) <= {found}
        result.append(replace(one, language=found) if found and sure else one)
    return result


def _folder(one: starting.Place) -> str:
    """A folder for the command, with its language if everything in it is in one."""
    return f'"{one.language}={named(one.path)[1:]}' if one.language else named(one.path)


def _new(task: str, documents: Sequence[starting.Place], deciding: Sequence[starting.Place], languages: Sequence[str], place: Path | None, permissions: Path | None) -> tuple[Path, list[str]]:
    """The program itself says whether it would make this project. Nothing is written."""
    if task in ("explain", "judge"):
        raise InvalidInput("only a project that was checked can be explained. Name its project file" if task == "explain" else "only a project that was checked can be judged. Name its project file")
    if place is None or permissions is None:
        raise InvalidInput("name the new folder for the check with --place" if place is None else "name a new permission file with --permissions")
    place, permissions = place.absolute(), permissions.absolute()
    starting.prepare(place, languages=tuple(languages), documents=documents, deciding=deciding, permissions=permissions, dry_run=True)
    words = ["new", named(place), *(f"--documents {_folder(x)}" for x in documents), *(f"--decided-by {_folder(x)}" for x in deciding),
             *(f"--language {x}" for x in languages), f"--permissions {named(permissions)}"]
    return place / starting.FILE, [" ".join([*words, *more, f"--actor {ACTOR}"]) for more in (["--dry-run"], [])]


def _archive(path: Path) -> Path:
    """An earlier audit is a folder or a ZIP file on this computer. It is not opened here."""
    found = starting.reached(path)
    if isinstance(found, Path):
        return found
    if found.kind == "file" and path.suffix.lower() == ".zip":
        return path.absolute()
    raise InvalidInput("the earlier audit is a folder or a ZIP file on this computer" if found.kind == "file" else str(found))


def _work(run: str, task: str, project: str, making: Sequence[str], archive: str, allowed: str, documents: bool, deciding: bool, unpaired: bool, several: bool, answers: str) -> list[tuple[str, list[str], str | tuple[str, ...]]]:
    """Each step: its sentence, its commands and what has to be said behind them."""
    actor = f" --actor {ACTOR}"
    begin = [("do.trial", [f"{run} {making[0]}"], ""), ("do.new", [f"{run} {making[1]}"], "")] if making else [("do.init", [f"{run} init {project}{actor}"], "")]
    begin += [("do.pairs", [f"{run} settings pairs {project}{allowed}", f"{run} settings pairs {project}{allowed} --take"], "")] if unpaired else []  # A new project has the answer from its trial.
    check = [f"{run} compare {project}{allowed}{actor}", f"{run} audit {project}{allowed}{actor}"]
    state = [f"{run} status {project}"]
    look = ("do.look", [*([] if task == "explain" else state), f"{run} next {project} --limit {NEXT}", f"{run} review search {project} --state all --limit {SHOWN}"], "")
    why = ("do.why", [f"{run} explain {project} ID"], "")
    agrees = [] if answers else [("do.agrees", [f"{run} statements {project} --lacking agrees --limit {PAIRS}"], "")]  # The judge gets these pairs too, and answers each one with a quotation.
    spoken = ("do.languages", [f"{run} settings languages {project}{allowed}", f"{run} settings languages {project}{allowed} --read SOURCE/PATH=LANGUAGE"], "")
    unread = ("do.unread", [f"{run} documents {project}"], "")
    judging = [("do.judge.next", [f"{run} judge next {project}"], ""), ("do.judge.record", [f'{run} judge record {project} {answers} --agent "NAME"'], ""), ("do.judge.again", [f"{run} judge status {project}"], "")] if answers else []
    if task == "judge":
        return [*judging, ("do.look.judge", [f"{run} next {project} --limit {NEXT}", f"{run} review search {project} --kind finding --limit {SHOWN}"], ""), why, unread]  # Everything together would be the whole project.
    if task == "explain":
        return [("do.now", [f"{run} status {project} --now{allowed}"], ""), look, *agrees, why, unread]
    if task == "first":
        return [*begin, ("do.check", check, ""), spoken, *judging, look, *agrees, why, unread]
    maps = (" --map documents=documents" if making and documents else "") + (" --map evidence=governing" if making and deciding else "")  # With several folders, only the trial run can tell.
    bring = f"{run} import {project} {archive}{maps}"
    marked = " --map NAME=SOURCE" if several and not maps else ""  # nobody can fill it in before the trial run
    return [*begin, ("do.read", [f"{run} snapshot {project}{allowed}{actor}"], ""), ("do.try", [f"{bring} --dry-run --json", f"{run} sources {project}"], ("do.map", "do.convert")), ("do.ask", [], ""), ("do.import", [f"{bring}{marked}{actor}", *check], "do.fill" if marked else ""), spoken,
            ("do.became", [f"{run} review earlier {project}", f"{run} explain {project} ID"], ""), *judging, look, *agrees, unread]


# Both ----------------------------------------------------------------------------------------

def _sayer(language: str):
    if language not in LANGUAGES:
        raise InvalidInput(f"a prompt is written in {' or '.join(LANGUAGES)}")
    return lambda name, **values: SENTENCES[name][LANGUAGES.index(language)].format(**values)


def _fenced(rows: Sequence[str], indent: int = 0) -> list[str]:
    """What has to stay letter by letter, below its sentence. Without the fence a chat would join both, and could change dashes and quotation marks. No path holds a backtick, see `named`."""
    return [f"{' ' * indent}{x}" for x in ("```", *rows, "```")]


def _numbered(say, steps: Iterable[tuple[str, list[str], str | tuple[str, ...]]]) -> list[str]:
    return [line for n, (text, commands, remark) in enumerate(steps, 1) for line in (f"{n}. {say(text)}", *(_fenced(commands, 3) if commands else []), *(say(x) for x in ((remark,) if isinstance(remark, str) else remark) if x))]


def _told(kind: str, language: str, lines: list[str], more: dict[str, object]) -> Outcome:
    return Outcome("agent prompt", {"prompt": kind, "language": language, "text": "\n".join(lines), **more}, lines)
