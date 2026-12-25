"""A folder for a first check, so that nobody has to write a project file from nothing."""
from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
import os
from pathlib import Path
import re
import stat
import time
import tomllib
from typing import Any
import unicodedata

from ..domain.errors import Conflict, InvalidInput
from ..domain.wire import canonical, utc_text
from ..extract.documents import FOREIGN, PAGES, TRANSCRIBERS
from ..extract.rewrite import written
from ..permissions import apart, ending, parse_permissions
from ..project import Project, load_project, parse_project
from ..sources import local, naming, select
from ..sources.files import is_link
from ..sources.manifest import media_type
from ..storage.blobs import write_atomic
from ..storage.store import Clock, system_clock
from . import pairs, sample, workspace
from .outcome import Outcome, count, quoted

FILE = "project.toml"
HEAD = """# What is checked, and against what. docs/FORMATS.md explains every key.
schema = 1
project = {name}
languages = {languages}

# Everything is evaluated for this time. Add --as-of now to a command to use the present instead.
as_of = {moment}
"""
DOCUMENTS = "# The documents to check. They are only read, never changed."
DECIDING = "# The documents that decide what is right, such as a policy or a contract."
OUTSIDE = " They lie outside of this folder, and only a permission file says where."
RULE = """
[[rules]]
id = "governing"
question = "obligation"
within = "all"
authority = {authority}
targets = {targets}
require_approval = true
"""
TERMS = """
# Your own words in each language, so that a sentence finds its counterpart in another one. Common words are known already.
# [[terms]]
# id = "parcel"
# names = {{ {names} }}
"""
VERSIONS = """
# Pages that are versions of each other. Each one is compared with its original, sentence by sentence. {lang} stands for the language.
"""
APART = """
# No page is the version of another one in another language, so nothing compares them as such.
translations = []
"""
SAMPLES = {"en": '["parcel", "parcels"]', "ar": '["طرد", "طرود"]'}
PERMISSIONS = """# Which folders KazProof may read for the project {name}. It never writes there.
# This file belongs to you and not to the project. docs/FORMATS.md explains every key.
schema = 1
project = {name}
"""
FOLDER = """
[[folder]]
source = {source}
path = {path}
"""
LONGEST = 500  # characters of a path in a permission file
_TAG = re.compile(r"([A-Za-z]{2,8}(?:-[A-Za-z0-9]{1,8})*)=(.+)", re.DOTALL)
_DEVICE = re.compile(r"(?i)(?:con|prn|aux|nul|com[0-9¹²³]|lpt[0-9¹²³]|conin\$|conout\$)")
EARLIER = ("application/msword", "application/vnd.ms-excel", "application/vnd.ms-powerpoint")  # The readers of Office only say of these older files that they have to be saved anew.
NAMED = 5  # files of a folder that nobody can read, by their names
UNNAMED = "check"  # the project in a folder whose name has no letters or figures that an ID can have
OBSTACLES = {
    "written": "{path} holds a sign that cannot stand in a project, such as a line break, or it is too long. Rename the folder or name another one",
    "relative": "{path} is no whole path, such as C:/work/docs or /home/kim/docs",
    "network": "{path} lies on another computer. Name a folder on a drive of this one, a connected drive with a letter counts",
    "missing": "there is no folder {path}",
    "file": "{path} is a file, name the folder that holds it",
    "closed": "{path} cannot be read by you, the system does not allow it",
    "twice": "{path} is named twice",
    "overlap": "{path} and {other} lie in each other. Every folder with documents needs a place of its own",
    "around": "the new folder {other} would lie in {path}. KazProof writes there, so it needs a place outside of the documents",
    "inside": "{path} lies in the new folder {other}. Name another place for the new folder",
    "settings": "the permission file {other} would lie in {path}. Name a folder that holds only the documents",
    "name": "{path} cannot be the name of a folder on every computer. Use letters, numbers, spaces and dashes",
    "full": "{path} already holds something, name a new folder",
}


@dataclass(frozen=True)
class Place:
    """A folder with documents that stays where it is. Without a language, the names of folders and files in it tell the language. `without` holds folders in it that are left out, such as an archive."""

    path: Path
    language: str | None = None
    without: tuple[str, ...] = ()


@dataclass(frozen=True)
class Obstacle:
    """Why a folder cannot be used. `kind` is one of OBSTACLES, so that a page can say it in its own language."""

    kind: str
    path: Path
    other: Path | None = None

    def __str__(self) -> str:
        return OBSTACLES[self.kind].format(path=self.path, other=self.other)


def _ident(folder: str) -> str:
    """The ID of a project that got no name: what an ID can hold of the name of its folder."""
    return re.sub(r"[^A-Za-z0-9]+", "-", folder).strip("-").lower()[:128] or UNNAMED


def name_of(project: str, folder: str) -> str:
    """What people read as the name of a project. An ID cannot hold the letters of every folder, and then the folder says more than what is left of it."""
    whole = folder.isascii() and re.search("[A-Za-z0-9]", folder)
    return folder if folder and not whole and project == _ident(folder) else project


def placed(text: str) -> Place:
    """`PATH`, or `LANGUAGE=PATH` if everything in the folder is in one language."""
    found = _TAG.fullmatch(text)
    return Place(Path(found[2]), found[1]) if found else Place(Path(text))


def reached(given: Path) -> Path | Obstacle:
    """The folder that this path leads to, or why nothing can be read there. Nothing on another computer is asked, not even whether it exists."""
    path = given.absolute()
    if not _writable(path):
        return Obstacle("written", given)
    if path.drive.startswith("\\"):
        return Obstacle("network", given)
    try:
        local.settled(path)  # Every link on the way, before one of them is followed.
        if ".." in path.parts or is_link(path.lstat()):  # A source is never a link itself, so the folder behind it is named.
            path = path.resolve(strict=True)
            if path.drive.startswith("\\"):
                return Obstacle("network", given)
        if not path.is_dir():
            path.lstat()
            return Obstacle("file", given)
        with os.scandir(path) as listing:
            next(listing, None)
    except local.Elsewhere:
        return Obstacle("network", given)
    except (FileNotFoundError, NotADirectoryError):
        return Obstacle("missing", given)
    except (OSError, RuntimeError, ValueError):
        return Obstacle("closed", given)
    return path


def _straight(path: Path) -> Path:
    """The whole path, without a step back in it."""
    path = path.absolute()
    return local.settled(path) if ".." in path.parts and not path.drive.startswith("\\") else path


def _writable(path: Path) -> bool:
    """Whether it can stand in one line of a file."""
    return len(str(path)) <= LONGEST and not any(unicodedata.category(c) in ("Cc", "Cs", "Zl", "Zp") for c in str(path))


def obstacles(folders: Sequence[Path], place: Path | None = None, permissions: Path | None = None) -> list[Obstacle]:
    """What speaks against reading these folders for a check in `place`. An empty list means that nothing does."""
    found: list[Obstacle] = []
    seen: list[tuple[Path, Path]] = []
    if place is not None and (wrong := _new(place)):
        found.append(wrong)
        place = None if wrong.kind in ("network", "written", "name") else place
    for given in folders:
        path = reached(given)
        if isinstance(path, Obstacle):
            found.append(path)
            continue
        real = path.resolve()
        for other, known in seen:
            if real == known:
                found.append(Obstacle("twice", given))
            elif workspace.overlap(real, known):
                found.append(Obstacle("overlap", given, other))
        seen.append((given, real))
        if place is not None and workspace.overlap(real, home := place.resolve()):
            found.append(Obstacle("around" if home.is_relative_to(real) else "inside", given, place))
        elif permissions is not None and permissions.resolve().is_relative_to(real):
            found.append(Obstacle("settings", given, permissions))
    return found


def counted(path: Path, most: int = 20_000, seconds: float = 2.0) -> dict[str, Any]:
    """How many files of a folder can be read as documents, by their names alone, which ones nobody can read, and which languages these names tell. `old` lists folders whose names say that their documents are old or unfinished, with how many there are, or none if there was no time to look into one of them. `more` tells that not everything was looked at."""
    told, until, pending = {"documents": 0, "foreign": 0, "other": 0}, time.monotonic() + seconds, [path]
    found: set[str] = set()
    old: dict[Path, int] = {}
    above: dict[Path, Path] = {}  # the folder in `old` that holds this one
    refused: list[str] = []
    result = lambda more: {**told, "unreadable": sorted(refused)[:NAMED], "languages": sorted(found), "old": [{"path": k.relative_to(path).as_posix(), "documents": n} for k, n in sorted(old.items()) if n or more], "more": more}  # noqa: E731
    while pending:
        try:
            with os.scandir(folder := pending.pop()) as listing:
                within = folder.relative_to(path).as_posix()
                for item in listing:
                    info = item.stat(follow_symlinks=False)
                    if stat.S_ISDIR(info.st_mode) and not is_link(info) and not select.ignored_directory(item.name, ()):
                        pending.append(inner := Path(item.path))
                        if (stem := above.get(folder)) or naming.set_aside(item.name):
                            above[inner] = stem or inner
                            old.setdefault(above[inner], 0)
                    elif stat.S_ISREG(info.st_mode) and not is_link(info):
                        kind = media_type(item.name)
                        own = "foreign" if kind in FOREIGN or kind in EARLIER else "documents" if kind in PAGES or kind in TRANSCRIBERS else "other"
                        told[own] += 1
                        if own == "foreign":
                            refused.append(f"{within}/{item.name}".removeprefix("./"))
                        if folder in above and own != "other":
                            old[above[folder]] += 1
                        if own == "documents":
                            found |= {x for x in SAMPLES if x not in found and any(s.sure for s in naming.slots(f"{within}/{item.name}".removeprefix("./"), x))}  # As the patterns of a new project are made.
                    if sum(told.values()) >= most or time.monotonic() > until:
                        return result(True)
        except OSError:
            continue  # The capture names every folder that it cannot read.
    return result(False)


def _new(place: Path) -> Obstacle | None:
    """A folder that is empty or does not exist yet, with a name that every system can hold."""
    if not _writable(place):
        return Obstacle("written", place)
    if place.drive.startswith("\\"):
        return Obstacle("network", place)
    if place.name != place.name.rstrip(" .") or re.search(r'[\\/:*?"<>|]', place.name) or _DEVICE.fullmatch(place.name.partition(".")[0].rstrip()):
        return Obstacle("name", Path(place.name))
    try:
        local.settled(place)
    except local.Elsewhere:
        return Obstacle("network", place)
    try:
        if place.is_dir():
            return Obstacle("full", place) if any(place.iterdir()) else None
        if os.path.lexists(place):
            return Obstacle("full", place)
        above = next((p for p in place.parents if p.exists()), None)
        return Obstacle("missing", place.parent) if above is None else Obstacle("file", above) if above.is_file() else None
    except OSError:
        return Obstacle("closed", place)


def prepare(folder: Path, *, name: str | None = None, languages: tuple[str, ...] = (), governing: bool = False, documents: Sequence[Place] = (), deciding: Sequence[Place] = (), permissions: Path | None = None,
            pair: bool | None = None, without: Sequence[Path] = (), example: bool = False, dry_run: bool = False, actor: str = "operator", clock: Clock = system_clock) -> Outcome:
    """Make the folder with its project file, a place for the documents and an empty workspace. Folders in `documents` and `deciding` stay where they are, and a permission file says where.

    `pair` is the answer of a person: the pages that belong together by their names are compared with each other, or none are. Without an answer they are only named."""
    if without:
        documents, deciding = _without_folders(documents, deciding, without)
    place, named = _straight(folder), [*documents, *deciding]
    if pair and not (documents and len(languages) > 1):
        raise InvalidInput("--pairs yes belongs to folders that are named with --documents, and to two languages. For a folder of the project use kazproof settings pairs when its documents are there")
    if example and (named or languages or governing or pair is not None):
        raise InvalidInput("the example brings its own documents and languages, name nothing else for it")
    if bool(named) != (permissions is not None):
        raise InvalidInput("name a new file with --permissions, outside of the project. It says where the folders lie, because a project may not say it" if named else "--permissions belongs to folders that stay where they are, name them with --documents or --decided-by")
    permissions = _straight(permissions) if permissions else None
    if permissions is not None:
        local.settled(permissions)  # It is refused before anything looks whether it is there.
    if found := obstacles([x.path for x in named], place, permissions):
        raise InvalidInput(str(found[0]) if found[0].kind != "full" else f"{folder.name} already holds something, name a new folder")
    if permissions is not None and os.path.lexists(permissions):
        raise InvalidInput(f"{permissions.name} exists already, name a new permission file")
    if name is None:
        name = _ident(place.name)
    moment = canonical(utc_text(clock()))
    sources = [*_sources("documents", documents, True), *_sources("governing", deciding, governing)]
    text = sample.PROJECT.format(name=canonical(name), moment=moment) if example else _project(name, tuple(languages) or ("en",), moment, sources)
    project = parse_project(text.encode("utf-8"), place)  # A wrong name or language is refused before anything is made.
    allowed = ""
    if permissions is not None:
        apart(permissions, place)
        allowed = PERMISSIONS.format(name=canonical(name)) + "".join(_folder(ident, reached(x.path)) for ident, x in sources if x)
        _readable(replace(project, permissions=parse_permissions(allowed.encode("utf-8"), name, place)), clock)
    found, seen = _matched(name, languages, moment, sources, place)
    if named and len(languages) > 1:
        if pair and not found.rows:
            raise InvalidInput(f"by their names pages belong together only if {seen['first']} is the main language. Name --language {seen['first']} first" if seen["first"] else "no page belongs to a page in another language by its name. Leave out --pairs, and describe them later with kazproof settings pairs or [[translations]]")
        text = _project(name, tuple(languages), moment, sources, found.locales, found.rows if pair else [], apart=pair is False)
        project = parse_project(text.encode("utf-8"), place)
    elif pair is False:
        text = _project(name, tuple(languages) or ("en",), moment, sources, apart=True)
        project = parse_project(text.encode("utf-8"), place)
    told = {"project": project.project, "folder": folder.name, "sources": [s.id for s in project.sources], "outside": [ident for ident, x in sources if x], "dry_run": dry_run, "pairs": {**seen, "found": bool(found.rows), "taken": bool(pair)}}
    told["old"] = [{"source": ident, "folder": y["path"], "documents": y["documents"]} for ident, x in sources if x and isinstance(at := reached(x.path), Path) for y in counted(at)["old"] if y["path"] not in x.without]
    about = [*_tongues(sources, languages), *_old(told["old"], sources), *_paired(told["pairs"], pair, languages, f"{_command('settings pairs', folder)}{_allowed(permissions)}", bool(named))]
    if dry_run:
        return Outcome("new", told, [f"Would make {folder.name} with a project file and an empty workspace. Nothing was written.", *_reading(sources), *about])
    if permissions is not None:
        permissions.parent.mkdir(parents=True, exist_ok=True)
        _write(permissions, allowed)
    try:
        for source in project.sources:
            if source.root is not None:
                source.root.mkdir(parents=True)
                for language in () if example else languages[1:]:
                    (source.root / language).mkdir()
        place.mkdir(parents=True, exist_ok=True)
        for path, content in sample.FILES.items() if example else ():
            (place / path).parent.mkdir(parents=True, exist_ok=True)
            _write(place / path, content)
        _write(place / FILE, text)
    except BaseException:
        if permissions is not None:
            permissions.unlink(missing_ok=True)  # It allows something for a project that does not exist.
        raise
    workspace.init(place / FILE, actor=actor, clock=clock)
    return Outcome("new", told, [*_next(folder, sources, languages, governing, permissions, example), *about])


def _matched(name: str, languages: Sequence[str], moment: str, sources: Sequence[tuple[str, Place | None]], base: Path) -> tuple[naming.Found, dict[str, Any]]:
    """The pages of the named folders by their names, what belongs together, and how many pages that covers."""
    names = pairs.Names()
    if len(languages) < 2 or not any(x for _, x in sources):
        return naming.Found(), {"declared": False, "languages": [], "rows": [], "more": [], "unknown": [], "first": "", "orders": {}}
    project = parse_project(_project(name, tuple(languages), moment, sources).encode("utf-8"), base)
    places = {ident: found for ident, x in sources if x and isinstance(found := reached(x.path), Path)}
    for source in project.sources:
        if source.id in places:
            names.pages[source.id], whole = pairs.names_in(replace(source, root=places[source.id]))
            names.more += [] if whole else [source.id]
    found = pairs.proposed(project, names)
    seen = pairs.told(parse_project(_project(name, tuple(languages), moment, sources, found.locales, found.rows).encode("utf-8"), base), names)
    orders = pairs.orders(project, names)
    return found, {**seen, "first": pairs.better(orders, project.languages[0]), "orders": orders}


def paired(documents: Sequence[Place], deciding: Sequence[Place], languages: Sequence[str]) -> dict[str, Any]:
    """The same that `kazproof new --dry-run` tells about pages in two languages, before there is a place for the new folder."""
    if found := obstacles([x.path for x in (*documents, *deciding)]):
        raise InvalidInput(str(found[0]))
    found, seen = _matched(UNNAMED, languages, canonical(utc_text(system_clock())), [*_sources("documents", documents, True), *_sources("governing", deciding, False)], Path.cwd())
    return {**seen, "found": bool(found.rows)}


def _write(path: Path, content: str) -> None:
    """Only as a new file, and whole or not at all. Whatever appeared there in the meantime stays as it is."""
    stream = path.open("x", encoding="utf-8", newline="\n")
    try:
        with stream:
            stream.write(content)
    except BaseException:
        path.unlink(missing_ok=True)
        raise


def _sources(name: str, given: Sequence[Place], here: bool) -> list[tuple[str, Place | None]]:
    """IDs of sources. They say nothing about the names of the folders, because an ID stands in every report."""
    return [(name if n == 1 else f"{name}-{n}", x) for n, x in enumerate(given, 1)] or ([(name, None)] if here else [])


def _allowed(permissions: Path | None) -> str:
    return f" --permissions {quoted(permissions)}" if permissions else ""


def _without_folders(documents: Sequence[Place], deciding: Sequence[Place], without: Sequence[Path]) -> tuple[list[Place], list[Place]]:
    """Each of the folders to leave out, at the named folder in which it lies."""
    places = [*documents, *deciding]
    roots = [found.resolve() if isinstance(found := reached(x.path), Path) else None for x in places]
    for given in without:
        inner = reached(given)
        if isinstance(inner, Obstacle):
            raise InvalidInput(str(inner))
        inner = inner.resolve()
        at = next((n for n, root in enumerate(roots) if root and root != inner and inner.is_relative_to(root)), None)
        if at is None:
            raise InvalidInput(f"{given} lies in none of the folders with documents, so there is nothing to leave out")
        places[at] = replace(places[at], without=tuple(dict.fromkeys([*places[at].without, inner.relative_to(roots[at]).as_posix()])))
    return places[:len(documents)], places[len(documents):]


def _old(found: Sequence[Mapping[str, Any]], sources: Iterable[tuple[str, Place | None]]) -> list[str]:
    """A name is only a hint, so the documents are read, and the person is asked."""
    places = {ident: x.path for ident, x in sources if x}
    lines = [f"{places[x['source']] / x['folder']} looks old or unfinished by its name{' and holds ' + count(x['documents'], 'document') if x['documents'] else ''}. {'What lies there decides' if x['source'].startswith('governing') else 'What lies there is checked'} like all others. If it does not count, add --exclude {quoted(places[x['source']] / x['folder'])}" for x in found]
    return ["", *lines] if lines else []


def _tongues(sources: Iterable[tuple[str, Place | None]], languages: Sequence[str]) -> list[str]:
    """A folder can say by its own name in which language everything in it is. That is a hint for the person who names it."""
    return [f"{x.path.name} looks like a folder in {tag}. If everything in it is, write {tag}={x.path}" for _, x in sources if x and not x.language and len(languages) > 1 and (tag := naming.language_of_folder(x.path.absolute().parts, languages)) in languages[1:]]


def _paired(seen: Mapping[str, Any], pair: bool | None, languages: Sequence[str], command: str, looked: bool) -> list[str]:
    """What the names tell about versions of one page. Nothing is compared as such before somebody said yes."""
    if len(languages) < 2 or not looked and pair is None:
        return []
    if pair is False:
        return ["", "No page is compared with a page in another language, as you said. Change it with kazproof settings pairs"]
    lines = ["", *(pairs.lines_of(seen["languages"], seen["rows"]) or [f"By their names all pages are in {languages[0]}"])]
    if seen["more"]:
        lines.append(f"Not every name was read in {', '.join(seen['more'])}, so there can be more")
    if seen["found"] and seen["first"]:
        lines.append(f"{pairs.better_line(seen['orders'], languages[0], seen['first'])}. If that is right, name --language {seen['first']} first")
    if pair:
        return [*lines, "Each of these pairs is compared, sentence by sentence"]
    if seen["found"]:
        return [*lines, "They are not compared with each other yet, because names are only a hint. If they belong together, add --pairs yes, or say it later with:", f"   {command} --take"]
    if seen["first"]:
        return [*lines, f"By their names they belong together if {seen['first']} is the main language, because a page without a sign counts as {languages[0]} now. Name --language {seen['first']} first"]
    return [*lines, "By their names no page belongs to a page in another language, so they are not compared with each other"]


def _patterns(tag: str, more: Iterable[str]) -> str:
    return f"{tag} = {written(list(dict.fromkeys([*pairs.usual(tag), *more])))}"


def _project(name: str, languages: tuple[str, ...], moment: str, sources: Sequence[tuple[str, Place | None]], locales: Mapping[str, Mapping[str, Sequence[str]]] | None = None, rows: Sequence[Mapping[str, Any]] = (), *, apart: bool = False) -> str:
    """`locales` holds what the names in a folder tell besides `ar`, and `rows` the pages that belong together."""
    more = languages[1:]
    text, told = HEAD.format(name=canonical(name), languages=canonical(list(languages)), moment=moment) + (APART if apart else ""), ""
    for ident, place in sources:
        places = "# Pages are in the first language. These are in another one.\nlocales = { " + ", ".join(_patterns(x, (locales or {}).get(ident, {}).get(x, ())) for x in more) + " }\n" if more else ""
        decides = ident.startswith("governing")
        about = (DECIDING if decides else DOCUMENTS) + (OUTSIDE if place else "")
        text += ("\n" + about if about != told else "") + f'\n[[sources]]\nid = "{ident}"\nkind = "files"\n' + ("elsewhere = true" if place else f'root = "{ident}"') + "\n"
        text += 'role = "obligation"\napproval = "approved"\n' if decides else 'role = "publication"\n'
        text += f"language = {canonical(place.language)}\n" if place and place.language else places
        text += f"exclude = {written([f'{x}/**' for x in place.without])}\n" if place and place.without else ""
        told = about
    if authority := [x for x, _ in sources if x.startswith("governing")]:
        text += RULE.format(authority=canonical(authority), targets=canonical([x for x, _ in sources if x not in authority]))
    if rows:
        text += VERSIONS + "\n".join("[[translations]]\n" + "".join(f"{k} = {written(v)}\n" for k, v in row.items()) for row in rows)
    return text + (TERMS.format(names=", ".join(x + " = " + SAMPLES.get(x, '["…"]') for x in languages)) if more else "")


def _folder(source: str, path: Path | Obstacle) -> str:
    if isinstance(path, Obstacle):
        raise InvalidInput(str(path))
    return FOLDER.format(source=canonical(source), path=canonical(path.as_posix()))


def _readable(project: Project, clock: Clock) -> None:
    """The same question that a capture asks first."""
    for source in project.sources:
        workspace.located(project, source, clock())


def _reading(sources: Iterable[tuple[str, Place | None]]) -> list[str]:
    return [f"{ident} is read in {x.path} and never changed" + (f", without {', '.join(x.without)}" if x.without else "") for ident, x in sources if x]


def _next(folder: Path, sources: Sequence[tuple[str, Place | None]], languages: tuple[str, ...], governing: bool, permissions: Path | None, example: bool) -> list[str]:
    more, allowed = languages[1:], _allowed(permissions)
    lines = [f"Made {folder.name} with " + ("an invented library and its project file." if example else "a project file." if all(x for _, x in sources) else "a project file and a folder for the documents."), ""]
    steps = []
    if not example and (here := [ident for ident, x in sources if x is None]):
        steps.append(f"Copy the {'documents to check' if here[0] == 'documents' else 'documents that decide what is right'} into {folder / here[0]}")
        if here[1:]:
            steps[0] += f"\n   and those that decide what is right into {folder / 'governing'}"
        if more:
            steps[0] += f"\n   Those in {' and '.join(more)} belong into {'the folder' if len(more) == 1 else 'folders'} of that name inside. Everything else counts as {languages[0]}"
    steps += [f"Compare what they say:\n   {_command('compare', folder)}{allowed}", f"Evaluate it:\n   {_command('audit', folder)}{allowed}", f"See the result in your browser:\n   {_command('dashboard', folder)} --open"]
    return lines + _reading(sources) + [line for n, step in enumerate(steps, 1) for line in f"{n}. {step}".split("\n")]


def _command(name: str, folder: Path) -> str:
    return f"kazproof {name} {quoted(folder / FILE)}"


def permit(config: Path, folders: Mapping[str, Path], permissions: Path, *, clock: Clock = system_clock) -> Outcome:
    """Say in a permission file where sources lie. An end that is still ahead stays, and everything else that the file allows stays word by word."""
    project = load_project(config)
    base, outside = config.resolve().parent, {s.id for s in project.sources if s.elsewhere}
    if not folders:
        raise InvalidInput("name at least one folder with --folder SOURCE=PATH")
    if unknown := next((x for x in folders if x not in outside), None):
        raise InvalidInput(f"{unknown} is no source with elsewhere = true" + (f", those are {', '.join(sorted(outside))}" if outside else ". This project has none"))
    places: dict[str, Path] = {}
    for source, given in folders.items():
        path = reached(given)
        if isinstance(path, Obstacle):
            raise InvalidInput(str(path))
        places[source] = path
    permissions = _straight(permissions)
    apart(permissions, base)
    raw = _stands(permissions)
    try:
        before = PERMISSIONS.format(name=canonical(project.project)) if raw is None else raw.decode("utf-8-sig")
    except ValueError:
        raise InvalidInput("cannot read the permission file") from None
    ends = {x.source: ending(x.until) for x in parse_permissions(before.encode("utf-8"), project.project, base).folders if x.source in places and x.until is not None and x.until > clock()}
    after = without(before, "folder", "source", places).rstrip("\n") + "\n" + "".join(_folder(k, v) + (f"until = {canonical(ends[k])}\n" if k in ends else "") for k, v in places.items())
    allowed = parse_permissions(after.encode("utf-8"), project.project, base)
    for inside in places.values():
        if permissions.resolve().is_relative_to(inside.resolve()):
            raise InvalidInput(str(Obstacle("settings", inside, permissions)))
    if missing := outside - {x.source for x in allowed.folders}:  # The others can be named later. Until then only these are looked at.
        project = replace(project, sources=tuple(s for s in project.sources if s.id not in missing))
    _readable(replace(project, permissions=allowed), clock)
    permissions.parent.mkdir(parents=True, exist_ok=True)
    if _stands(permissions) != raw:
        raise Conflict("the permission file was changed by somebody else at the same time. Nothing was written, try again")
    write_atomic(permissions, after.encode("utf-8"))
    return Outcome("permit", {"project": project.project, "sources": sorted(places), "missing": sorted(missing)},
                   [f"{count(len(places), 'folder')} may be read now, never changed.", *(f"The permission for {k} ends on {v}, as before" for k, v in sorted(ends.items())), *(f"{x} has no folder yet" for x in sorted(missing))])


def _stands(path: Path) -> bytes | None:
    try:
        return path.read_bytes()
    except FileNotFoundError:
        return None
    except OSError:
        raise InvalidInput("cannot read the permission file") from None


def without(text: str, table: str, key: str, names: Iterable[str]) -> str:
    """A permission file without the tables of this kind that have one of these names, such as the folders of these sources. If it is written in a way that this cannot take apart, nothing is changed."""
    kept, names = [], set(names)
    for part in re.split(r"(?m)^(?=[ \t]*\[)", text):
        if part.lstrip().startswith("[[") and _named(part, table, key) & names:
            lines = part.splitlines(keepends=True)
            last = max(n for n, x in enumerate(lines) if x.strip() and not x.lstrip().startswith("#"))
            rest = "".join(lines[last + 1:])  # Remarks behind it belong to what follows.
            part = rest if rest.strip() else ""
        kept.append(part)
    left = "".join(kept)
    wanted = tomllib.loads(text)
    if table in wanted:
        wanted[table] = [x for x in wanted[table] if x[key] not in names]
    found = _loaded(left)
    if found is None or {table: [], **found} != {table: [], **wanted}:
        raise InvalidInput("this permission file is written in a way that only you can change. Open it and change it yourself")
    return left


def _loaded(text: str) -> dict | None:
    try:
        return tomllib.loads(text)
    except ValueError:
        return None


def _named(part: str, table: str, key: str) -> set[str]:
    rows = (_loaded(part) or {}).get(table)
    return {x[key] for x in rows if isinstance(x.get(key), str)} if isinstance(rows, list) else set()
