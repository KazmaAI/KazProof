"""Validate local workspace declarations without acquiring sources."""
from __future__ import annotations

from collections.abc import Collection, Mapping, Sequence
from dataclasses import asdict, dataclass, field, replace
from datetime import datetime
from decimal import Decimal
from graphlib import CycleError, TopologicalSorter
import json
from pathlib import Path
import re
import stat
import tomllib
from typing import Any
from urllib.parse import urlsplit

from .compare.translated import KINDS as DIFFERENCES
from .domain.errors import InvalidInput
from .domain.people import person, unseen
from .domain.records import SEVERITIES
from .domain.scope import Scope
from .extract.html import Page
from .extract.structured import parse_key
from .permissions import Permissions, load_permissions, origin_of
from .sources import local, routes, select
from .sources.address import decoded
from .sources.routes import Omission, Route, Site
from .sources.translations import Exemption, Labels, Term, Translation, Way, missing_fields


@dataclass(frozen=True)
class Access:
    network: bool = False
    execute_examples: bool = False
    remote_models: bool = False


@dataclass(frozen=True)
class Source:
    id: str
    kind: str
    root: Path | None  # None for a folder outside of the project, which only a permission file can name
    role: str
    include: tuple[str, ...] = ("**",)
    exclude: tuple[str, ...] = ()
    revision: str | None = None
    max_file_bytes: int = 20 * 1024 * 1024
    language: str | None = None
    locales: Mapping[str, tuple[str, ...]] = field(default_factory=dict)
    owner: str | None = None
    approval: str = "unstated"
    scope: Scope = field(default_factory=Scope)
    readers: tuple[str, ...] = ()
    scans: tuple[str, ...] = ()  # pictures that are pages, all others only illustrate something
    address: str | None = None  # of a published site, which has no directory
    start: tuple[str, ...] = ()  # paths below the address that are read first
    max_pages: int = 1000
    max_age_days: int = 7  # after which the last capture is no longer enough
    elsewhere: bool = False  # its folder lies outside of the project
    by_program: bool = False  # a program hands over the documents of another system, and not a folder of pages
    scopes: tuple[str, ...] = ()  # parts of the other system that are read
    accept_hidden: bool = False  # documents that the connector may not read are no gap
    relist_days: int = 30  # after which everything is listed again

    @property
    def ages(self) -> bool:
        """It can change without anybody here noticing it. Files can be read again at any time."""
        return self.kind in ("live", "feed") or self.elsewhere


@dataclass(frozen=True)
class Rule:
    id: str
    question: str
    within: str
    authority: tuple[str, ...]
    targets: tuple[str, ...]
    require_approval: bool


@dataclass(frozen=True)
class Registry:
    """A file that lists public names, such as settings or the options of a program that no reader understands."""

    id: str
    source: str
    path: str
    names: str = "keys"
    key: str | None = None  # the table or list that holds the names


@dataclass(frozen=True)
class Reference:
    """A table for readers that is generated from a program, or from a file with settings or rows."""

    id: str
    source: str
    command: str | None
    path: str | None
    key: str | None
    show: str  # options, commands, values or rows
    columns: tuple[str, ...]
    words: Mapping[str, Mapping[str, str]] = field(default_factory=dict)  # by language


@dataclass(frozen=True)
class Given:
    """A file of a source, or a folder with everything in it, that an example finds when it starts."""

    source: str
    path: str
    to: str = ""  # in the folder of the example


@dataclass(frozen=True)
class Expected:
    """What has to happen when an example is executed."""

    code: int = 0
    output: tuple[str, ...] = ()  # texts that have to be in it
    absent: tuple[str, ...] = ()
    shown: str = ""  # words of the sample in which the page shows the output
    files: Mapping[str, tuple[str, ...]] = field(default_factory=dict)  # files that have to exist, with texts that have to be in them


@dataclass(frozen=True)
class Control:
    """A small mistake that has to be noticed. Without it nobody knows whether the check could fail at all."""

    id: str
    replace: str = ""  # these words of the sample
    by: str = ""
    without: str = ""  # or leave out this file
    because: tuple[str, ...] = ()  # texts that have to be in the output then


@dataclass(frozen=True)
class Example:
    """A sample of a page that can be executed. Whether it may be is decided by the permission file."""

    id: str
    source: str
    path: str
    block: str  # words that stand in exactly one sample of the page
    file: str  # the sample is written to it
    run: tuple[str, ...]
    expect: Expected
    controls: tuple[Control, ...]
    files: tuple[Given, ...] = ()


@dataclass(frozen=True)
class Internal:
    """Names of the product that no document has to describe, and why."""

    id: str
    names: tuple[str, ...]
    reason: str


@dataclass(frozen=True)
class Gate:
    """How many new problems may pass. What has no limit is told and stops nothing."""

    new: tuple[tuple[str, int], ...] = ()  # by severity
    questions: int | None = None
    tables: int | None = None  # generated ones that a change makes outdated
    enabled: bool = True


@dataclass(frozen=True)
class Checks:
    """How a proposed change is checked where no workspace is at hand, and what may be done with the result."""

    claims: tuple[str, ...] = ()  # files of claims, beside the project file
    extract: tuple[str, ...] | None = None  # sources whose pages are read into statements, or all that have readers
    compare: bool = False  # whether documents are compared with each other
    comment: bool = False  # whether the result may be shown to everybody who can see the change


@dataclass(frozen=True)
class Project:
    schema: int
    project: str
    languages: tuple[str, ...]
    as_of: datetime
    sources: tuple[Source, ...]
    rules: tuple[Rule, ...]
    access: Access
    state: Path
    reports: Path
    terms: tuple[Term, ...] = ()
    max_age_days: int | None = None  # after which a measured figure or a recorded run counts as old
    registries: tuple[Registry, ...] = ()
    internal: tuple[Internal, ...] = ()
    references: tuple[Reference, ...] = ()
    examples: tuple[Example, ...] = ()
    sites: tuple[Site, ...] = ()
    translations: tuple[Translation, ...] = ()
    permissions: Permissions | None = None  # what the operator allows this run, never from the project file
    change: Checks = field(default_factory=Checks)
    gate: Gate | None = None
    shown_to: tuple[str, ...] = ()  # the state is a copy that holds only what these people or groups may read
    judge: bool = True  # an AI agent judges what the rules find. Only `[judge] enabled = false` ends that
    apart: bool = False  # somebody said that no page is the version of another one, with `translations = []`

    def without(self, closed: Collection[str]) -> Project:
        """The project as somebody sees it who may not know of these sources. What needs one of them is left out as a whole."""
        def seen(item: Any) -> bool:
            files = getattr(item, "files", ())
            return not closed.intersection(x for x in (*(getattr(item, n, None) for n in ("source", "rendered", "versions")), *(f.source for f in files)) if isinstance(x, str))
        closed = frozenset(closed)
        left = {n: tuple(filter(seen, getattr(self, n))) for n in ("registries", "references", "examples", "sites", "translations")}
        rules = [replace(x, authority=tuple(s for s in x.authority if s not in closed), targets=tuple(s for s in x.targets if s not in closed)) for x in self.rules]
        extract = self.change.extract and tuple(s for s in self.change.extract if s not in closed)
        return replace(self, sources=tuple(s for s in self.sources if s.id not in closed), rules=tuple(x for x in rules if x.authority and x.targets), change=replace(self.change, extract=extract), **left)


QUESTIONS = {"behavior", "obligation", "publication", "measurement", "translation"}
KINDS = ("files", "html", "git", "live", "feed")
LIVE_OPTIONS = ("address", "start", "max_pages", "max_age_days")
FEED_OPTIONS = ("scopes", "accept_hidden", "relist_days", "max_age_days")
FOLDER_OPTIONS = ("elsewhere", "max_age_days")
APPROVALS = ("approved", "draft", "unstated")
COLUMNS = {"options": ("name", "takes", "default", "allowed", "meaning"), "commands": ("name", "meaning"), "values": ("name", "value")}  # rows have those of their file
TABLES = {"options": ("name", "default", "meaning"), "commands": ("name", "meaning"), "values": ("name", "value"), "rows": ("name",)}
LISTS = ("keys", "symbols", "headings", "files", "operations")  # what a registry can list
LIMIT = 256 * 1024
SHOWN = "shown-to.json"  # stands in a state that was made for others
ELSEWHERE = ". For a folder anywhere else write elsewhere = true instead, and name the folder in a permission file"
CONDITIONS = ("screens", "paper", "setting")  # under which a style sheet can hide a part of a page
SITE_OPTIONS = ("base", "content", "languages", "views", "strings", "generated", "own", "variables", "includes", "outside", "omissions")
TRANSLATION_OPTIONS = ("versions", "original", "languages", "pages", "catalogs", "names", "fallback", "labels", "variables", "base", "content", "exceptions", "review")
SOURCE_OPTIONS = ("include", "exclude", "revision", "max_file_bytes", "language", "locales", "owner", "approval",
                  "scope", "effective_from", "effective_to", "readers", "root", "elsewhere", "scans", *LIVE_OPTIONS, *(x for x in FEED_OPTIONS if x not in LIVE_OPTIONS))


def _table(value, location, required, optional=()):
    if not isinstance(value, dict):
        raise InvalidInput(f"{location} expected table")
    for key in value:
        if key not in required and key not in optional:
            raise InvalidInput(f"unknown key {location}.{ascii(key)[1:-1]}")
    for key in required:
        if key not in value:
            raise InvalidInput(f"missing {location}.{key}")
    return value


def _name(value, location):
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,127}", value):
        raise InvalidInput(f"{location} expected identifier")
    return value


def _people(values, location):
    """People and teams, in the letters of every script. Nobody may read a name that looks like another one, so it has no sign that is not seen."""
    if not isinstance(values, list) or not values:
        raise InvalidInput(f"{location} expected nonempty list")
    if any(not isinstance(x, str) or not x[:1].isalnum() or x != " ".join(x.split()) or len(x) > 128 or not x.isprintable() or unseen(x) for x in values):
        raise InvalidInput(f"{location} expected the name of a person or team, with letters, numbers and spaces")
    if len(set(map(person, values))) != len(values):
        raise InvalidInput(f"{location} duplicate name")
    return tuple(values)


def _names(values, location, allowed=None, what="source"):
    if not isinstance(values, list) or not values:
        raise InvalidInput(f"{location} expected nonempty list")
    names = tuple(_name(v, location) for v in values)
    if len(set(map(str.casefold, names))) != len(names):
        raise InvalidInput(f"{location} duplicate name")
    if allowed is not None and (unknown := [n for n in names if n not in allowed]):
        raise InvalidInput(f"{location} unknown {what} {unknown[0]}")
    return names


def _patterns(values, location):
    if not isinstance(values, list) or not values:
        raise InvalidInput(f"{location} expected nonempty list of path patterns")
    for value in values:
        try:
            select.check(value)
        except InvalidInput as error:
            raise InvalidInput(f"{location} {error}") from None
    return tuple(values)


def _live(row, loc):
    """A published site. Whether it may be asked is decided by the permission file and never here."""
    address = row["address"]
    try:
        origin = origin_of(address)
        path = urlsplit(address).path
        if not path.endswith("/") or "?" in address or "#" in address or any(p in ("", ".", "..") for p in path.split("/")[1:-1]) or re.search("(?i)%2f|%5c|%2e", path):
            raise InvalidInput(f"{address} expected the address of a folder that ends in a slash, without a query")
    except InvalidInput as error:
        raise InvalidInput(f"{loc}.address {error}") from None
    result = {"address": origin + path}
    if "start" in row:
        starts = _texts(row["start"], f"{loc}.start")
        found = [decoded(x.lstrip("/")) for x in starts]
        if None in found or any("?" in x or "#" in x for x in starts):
            raise InvalidInput(f"{loc}.start expected paths below the address, such as en/ or guide/start.html")
        result["start"] = tuple(dict.fromkeys(found))
    return result | _numbers(row, loc, max_pages=50000, max_age_days=3650)


def _numbers(row, loc, **tops):
    for key, top in tops.items():
        if key in row and (type(row[key]) is not int or not 1 <= row[key] <= top):
            raise InvalidInput(f"{loc}.{key} expected a number from 1 to {top}")
    return {key: row[key] for key in tops if key in row}


def _feed(row, loc):
    """Documents of another system. Without a folder of pages a program hands them over, and which one it is only the permission file tells."""
    result = {"scopes": _texts(row["scopes"], f"{loc}.scopes"), "by_program": "root" not in row}
    if "accept_hidden" in row:
        if type(row["accept_hidden"]) is not bool:
            raise InvalidInput(f"{loc}.accept_hidden expected boolean")
        result["accept_hidden"] = row["accept_hidden"]
    return result | _numbers(row, loc, relist_days=3650, max_age_days=3650)


def _elsewhere(row, loc):
    """A project can come from anybody, so it never names a folder of this computer itself."""
    if row["elsewhere"] is not True:
        raise InvalidInput(f"{loc}.elsewhere expected true, or root instead")
    return {"elsewhere": True} | _numbers(row, loc, max_age_days=3650)


def _options(row, loc, languages):
    """Optional source settings. Each has a safe default and a named error."""
    result = {}
    for key in ("include", "exclude", "scans"):
        if key in row:
            result[key] = _patterns(row[key], f"{loc}.{key}")
    if "max_file_bytes" in row:
        size = row["max_file_bytes"]
        if type(size) is not int or not 1 <= size <= 1024 ** 3:
            raise InvalidInput(f"{loc}.max_file_bytes expected 1 to 1073741824")
        result["max_file_bytes"] = size
    if "revision" in row:
        revision = row["revision"]
        if row["kind"] != "git":
            raise InvalidInput(f"{loc}.revision only applies to git sources")
        if not isinstance(revision, str) or not re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_./~^@{}+-]{0,199}", revision):
            raise InvalidInput(f"{loc}.revision expected a branch, tag or commit")
        result["revision"] = revision
    elif row["kind"] == "git":
        result["revision"] = "HEAD"
    if "language" in row:
        if row["language"] not in languages:
            raise InvalidInput(f"{loc}.language expected one of the project languages")
        result["language"] = row["language"]
    if "locales" in row:
        table = _table(row["locales"], f"{loc}.locales", (), languages)
        result["locales"] = {k: _patterns(v, f"{loc}.locales.{k}") for k, v in table.items()}
    if "owner" in row:
        result["owner"] = _people([row["owner"]], f"{loc}.owner")[0]
    if "approval" in row:
        if row["approval"] not in APPROVALS:
            raise InvalidInput(f"{loc}.approval expected approved, draft or unstated")
        result["approval"] = row["approval"]
    if "readers" in row:
        result["readers"] = _people(row["readers"], f"{loc}.readers")
    if row.keys() & {"scope", "effective_from", "effective_to"}:
        try:
            result["scope"] = Scope.written(row)
        except InvalidInput as error:
            raise InvalidInput(f"{loc} {error}") from None
    return result


def _records(data, section, fields, optional=()):
    rows = data[section]
    if not isinstance(rows, list) or not 1 <= len(rows) <= 256:
        raise InvalidInput(f"{section} expected 1 to 256 tables")
    seen = set()
    for index, row in enumerate(rows):
        loc = f"{section}[{index}]"
        _table(row, loc, fields, optional)
        key = _name(row["id"], loc + ".id").casefold()
        if key in seen:
            raise InvalidInput(f"{loc}.id duplicate identifier")
        seen.add(key)
        yield loc, row


def _root(base, value, location):
    if not isinstance(value, str) or not value.isprintable():
        raise InvalidInput(f"{location} expected local path")
    parts = value.split("/")
    if len(parts) > 64:
        raise InvalidInput(f"{location} too deep")
    for part in parts:
        if (not part or part.endswith((" ", ".")) or re.search(r'[\\:*?"<>|]', part)
                or re.fullmatch(r"(?i:con|prn|aux|nul|com[0-9¹²³]|lpt[0-9¹²³]|conin\$|conout\$)",
                                part.split(".")[0].rstrip())):
            raise InvalidInput(f"{location} invalid relative directory, expected a folder below the project file such as docs/help" + ELSEWHERE * location.startswith("sources"))
    return base.joinpath(*parts)


def _directories(base, roots, committed=()):
    """Separate directories. Committed trees are read from Git objects, so they may contain the others."""
    seen = []
    for loc, path in roots:
        parts = tuple(p.casefold() for p in path.parts)
        for other, prior in seen:
            length = min(len(parts), len(prior))
            if parts[:length] == prior[:length]:
                raise InvalidInput(f"{loc} overlaps {other}")
        seen.append((loc, parts))

    # Check each ancestor before descending, including Windows junctions.
    for loc, path in [*roots, *committed]:
        current = base if path.is_relative_to(base) else Path(path.anchor)
        for part in path.relative_to(current).parts:
            current /= part
            try:
                info = current.lstat()
            except FileNotFoundError:
                break
            except OSError:
                raise InvalidInput(f"{loc} cannot inspect directory") from None
            if (not stat.S_ISDIR(info.st_mode)
                    or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT):
                raise InvalidInput(f"{loc} expected directory without links")


def _terms(data, languages):
    result, taken = [], {}
    for loc, row in _records(data, "terms", ("id", "names"), ("scope", "avoid", "gender")) if "terms" in data else ():
        words = {}
        for name in ("names", "avoid"):
            table = _table(row.get(name, {}), f"{loc}.{name}", (), languages)
            for tag, values in table.items():
                if not isinstance(values, list) or not values or any(not isinstance(v, str) or not v.strip() for v in values):
                    raise InvalidInput(f"{loc}.{name}.{tag} expected a nonempty list of names")
            words[name] = {k: tuple(dict.fromkeys(" ".join(x.split()) for x in v)) for k, v in table.items()}
        if not words["names"]:
            raise InvalidInput(f"{loc}.names expected names in at least one language")
        for tag, values in words["names"].items():
            for value in values:
                if taken.setdefault((tag, value.casefold()), row["id"]) != row["id"]:
                    raise InvalidInput(f"{loc}.names.{tag} {value} already belongs to the term {taken[tag, value.casefold()]}")
        try:
            scope = Scope.written(row)
        except InvalidInput as error:
            raise InvalidInput(f"{loc} {error}") from None
        gender = _pairs(row.get("gender", {}), f"{loc}.gender", words["names"])
        if wrong := next((k for k, v in gender.items() if v not in ("feminine", "masculine")), None):
            raise InvalidInput(f"{loc}.gender.{wrong} expected feminine or masculine")
        result.append(Term(row["id"], words["names"], scope.dims, words["avoid"], gender))
    return tuple(result)


def _registries(data, ids):
    for loc, row in _records(data, "registries", ("id", "source", "path"), ("names", "key")) if "registries" in data else ():
        if row["source"] not in ids:
            raise InvalidInput(f"{loc}.source unknown source")
        path, = _patterns([row["path"]], f"{loc}.path")
        names, key = row.get("names", "keys"), row.get("key")
        if names not in LISTS:
            raise InvalidInput(f"{loc}.names expected one of {', '.join(LISTS)}")
        if key is not None:
            if names != "keys":
                raise InvalidInput(f"{loc}.key only applies to names = \"keys\"")
            if not isinstance(key, str):
                raise InvalidInput(f"{loc}.key expected a key such as options or commands[name=export].options")
            try:
                parse_key(key)
            except InvalidInput as error:
                raise InvalidInput(f"{loc}.key {error}") from None
        yield Registry(row["id"], row["source"], path, names, key)


def _internal(data):
    for loc, row in _records(data, "internal", ("id", "names", "reason")) if "internal" in data else ():
        names = row["names"]
        if not isinstance(names, list) or not names or any(not isinstance(n, str) or not n.strip() for n in names):
            raise InvalidInput(f"{loc}.names expected a nonempty list of names")
        if not isinstance(row["reason"], str) or not row["reason"].strip():
            raise InvalidInput(f"{loc}.reason expected the reason why no document describes them")
        yield Internal(row["id"], tuple(dict.fromkeys(" ".join(n.split()) for n in names)), " ".join(row["reason"].split()))


def _references(data, ids):
    for loc, row in _records(data, "references", ("id", "source"), ("command", "path", "key", "show", "columns", "words")) if "references" in data else ():
        if row["source"] not in ids:
            raise InvalidInput(f"{loc}.source unknown source")
        command, path, key = row.get("command"), row.get("path"), row.get("key")
        if (command is None) == (path is None):
            raise InvalidInput(f"{loc} expected either command or path")
        if command is not None and (not isinstance(command, str) or not command.strip()):
            raise InvalidInput(f"{loc}.command expected a command such as records export")
        if path is not None and "*" in _patterns([path], f"{loc}.path")[0]:
            raise InvalidInput(f"{loc}.path expected one file")
        if key is not None:
            if path is None or not isinstance(key, str):
                raise InvalidInput(f"{loc}.key expected a key in the file of path")
            try:
                parse_key(key)
            except InvalidInput as error:
                raise InvalidInput(f"{loc}.key {error}") from None
        views = ("options", "commands") if command else ("values", "rows")
        show = row.get("show", views[0])
        if show not in views:
            raise InvalidInput(f"{loc}.show expected {' or '.join(views)}")
        columns, known = row.get("columns", TABLES[show]), COLUMNS.get(show)
        if not isinstance(columns, (list, tuple)) or not columns or any(not isinstance(c, str) or not c.strip() for c in columns) or len(set(columns)) != len(columns):
            raise InvalidInput(f"{loc}.columns expected a nonempty list of different names")
        if known and (unknown := [c for c in columns if c not in known]):
            raise InvalidInput(f"{loc}.columns unknown column {unknown[0]}, expected {', '.join(known)}")
        words = row.get("words", {})
        if not isinstance(words, dict) or any(not isinstance(x, dict) or any(not isinstance(v, str) or not v.strip() for v in x.values()) for x in words.values()):
            raise InvalidInput(f"{loc}.words expected a table of words for each language")
        yield Reference(row["id"], row["source"], " ".join(command.split()) if command else None, path, key, show, tuple(columns), {k: dict(v) for k, v in words.items()})


def _inside(value, location):
    """A path below the folder of an example."""
    if not isinstance(value, str) or not value.isprintable() or len(value) > 200 or value.startswith("-") or any(p in ("", ".", "..") or "\\" in p for p in value.split("/")):
        raise InvalidInput(f"{location} expected a path such as data/rows.csv in the folder of the example")
    return value


def _words(row, key, loc):
    """Words that are looked for in a sample, on one or more of its lines."""
    value = row.get(key)
    if not isinstance(value, str) or not value.strip() or len(value) > 2000:
        raise InvalidInput(f"{loc}.{key} expected words of a sample")
    return value


def _expected(row, loc):
    _table(row, loc, (), ("code", "output", "absent", "shown", "files"))
    if not row:
        raise InvalidInput(f"{loc} expected what has to happen, at least code = 0")
    code = row.get("code", 0)
    if type(code) is not int or not 0 <= code <= 255:
        raise InvalidInput(f"{loc}.code expected a number from 0 to 255")
    files = _table(row.get("files", {}), f"{loc}.files", (), row.get("files", {}) if isinstance(row.get("files", {}), dict) else ())
    return Expected(code, *(_texts(row[k], f"{loc}.{k}") if k in row else () for k in ("output", "absent")), _words(row, "shown", loc) if "shown" in row else "",
                    {_inside(k, f"{loc}.files"): _texts(v, f"{loc}.files.{k}", empty=True) for k, v in files.items()})


def _controls(rows, loc):
    if not isinstance(rows, list) or not 1 <= len(rows) <= 16:
        raise InvalidInput(f"{loc} expected at least one mistake that has to be noticed")
    for where, row in _records({"controls": rows}, "controls", ("id",), ("replace", "by", "without", "because")):
        where = f"{loc}{where.removeprefix('controls')}"
        if ("replace" in row) == ("without" in row) or ("by" in row) != ("replace" in row):
            raise InvalidInput(f"{where} expected either replace with by, or without")
        if "by" in row and (not isinstance(row["by"], str) or row["by"] == row["replace"]):
            raise InvalidInput(f"{where}.by expected other words")
        yield Control(row["id"], _words(row, "replace", where) if "replace" in row else "", row.get("by", ""), _inside(row["without"], f"{where}.without") if "without" in row else "",
                      _texts(row["because"], f"{where}.because") if "because" in row else ())


def _examples(data, ids):
    for loc, row in _records(data, "examples", ("id", "source", "path", "block", "file", "run", "expect", "controls"), ("files",)) if "examples" in data else ():
        if row["source"] not in ids:
            raise InvalidInput(f"{loc}.source unknown source")
        if "*" in _patterns([row["path"]], f"{loc}.path")[0]:
            raise InvalidInput(f"{loc}.path expected one page")
        run = row["run"]
        if not isinstance(run, list) or not 1 <= len(run) <= 64 or any(not isinstance(x, str) or not x.isprintable() or len(x) > 2000 for x in run) or not run[0] or run[0].startswith("-"):
            raise InvalidInput(f"{loc}.run expected a list with a program and its arguments, such as [\"python\", \"example.py\"]")
        files, given = [], row.get("files", [])
        if not isinstance(given, list) or len(given) > 64:
            raise InvalidInput(f"{loc}.files expected at most 64 tables with source and path")
        for index, item in enumerate(given):
            where = f"{loc}.files[{index}]"
            _table(item, where, ("source", "path"), ("to",))
            if item["source"] not in ids:
                raise InvalidInput(f"{where}.source unknown source")
            path = "" if item["path"] == "." else _inside(item["path"], f"{where}.path")
            files.append(Given(item["source"], path, _inside(item["to"], f"{where}.to") if "to" in item else ""))
        yield Example(row["id"], row["source"], row["path"], _words(row, "block", loc), _inside(row["file"], f"{loc}.file"), tuple(run), _expected(row["expect"], f"{loc}.expect"), tuple(_controls(row["controls"], f"{loc}.controls")), tuple(files))


def _texts(values, location, *, empty=False):
    """Texts without a line break, at least one unless `empty`."""
    if not isinstance(values, list) or not (values or empty) or any(not isinstance(v, str) or not v.strip() or not v.isprintable() for v in values):
        raise InvalidInput(f"{location} expected a nonempty list of texts")
    return tuple(dict.fromkeys(values))


def _pairs(value, location, allowed=None):
    table = _table(value, location, (), allowed if allowed is not None else value if isinstance(value, dict) else ())
    if any(not isinstance(v, str) or not v.strip() or not v.isprintable() for v in table.values()):
        raise InvalidInput(f"{location} expected texts")
    return dict(table)


def _routed(pattern, location, known=None):
    try:
        if not isinstance(pattern, str) or "*" in pattern or "?" in pattern:
            raise InvalidInput("expected a path that uses names such as {page} and no wildcard")
        routes.check(pattern, known)
    except InvalidInput as error:
        raise InvalidInput(f"{location} {error}") from None
    return pattern


def _omissions(rows, loc, views):
    if not isinstance(rows, list) or len(rows) > 256:
        raise InvalidInput(f"{loc} expected at most 256 tables")
    seen = set()
    for index, row in enumerate(rows):
        where = f"{loc}[{index}]"
        _table(row, where, ("id", "reason"), ("pages", "headings", "texts", "views"))
        if _name(row["id"], where + ".id").casefold() in seen:
            raise InvalidInput(f"{where}.id duplicate identifier")
        seen.add(row["id"].casefold())
        if not isinstance(row["reason"], str) or not row["reason"].strip():
            raise InvalidInput(f"{where}.reason expected the reason why readers do not get this")
        if not row.keys() & {"pages", "headings", "texts"}:
            raise InvalidInput(f"{where} expected pages, headings or texts, so that it does not cover everything")
        chosen = _names(row["views"], f"{where}.views") if "views" in row else ()
        if unknown := set(chosen) - {*views, "page", *CONDITIONS}:
            raise InvalidInput(f"{where}.views has no view {sorted(unknown)[0]}, expected one of {', '.join(['page', *CONDITIONS, *views])}")
        yield Omission(row["id"], " ".join(row["reason"].split()), _patterns(row["pages"], f"{where}.pages") if "pages" in row else ("**",),
                       *(_texts(row[k], f"{where}.{k}") if k in row else () for k in ("headings", "texts")), chosen)


def _sites(data, sources, languages):
    known = {s.id: s for s in sources}
    for loc, row in _records(data, "sites", ("id", "source", "rendered", "pages"), SITE_OPTIONS) if "sites" in data else ():
        for name, roles in (("source", ("publication", "translation")), ("rendered", ("publication",))):
            if row[name] not in known:
                raise InvalidInput(f"{loc}.{name} unknown source")
            if known[row[name]].role not in roles:
                raise InvalidInput(f"{loc}.{name} expected a source with the role {' or '.join(roles)}")
        if row["source"] == row["rendered"]:
            raise InvalidInput(f"{loc}.rendered expected another source than the written pages")
        rows, found = row["pages"], []
        if not isinstance(rows, list) or not 1 <= len(rows) <= 1024:
            raise InvalidInput(f"{loc}.pages expected 1 to 1024 tables with from and to")
        for index, item in enumerate(rows):
            _table(item, f"{loc}.pages[{index}]", ("from", "to"))
            written = _routed(item["from"], f"{loc}.pages[{index}].from")
            found.append(Route(written, _routed(item["to"], f"{loc}.pages[{index}].to", {"lang", *routes.fields(written)})))
        views = {}
        common = {"target", "lang"}.union(set.intersection(*(set(routes.fields(x.written)) for x in found)))
        for name, pattern in _pairs(row.get("views", {}), f"{loc}.views").items():
            if _name(name, f"{loc}.views") in ("page", *CONDITIONS):
                raise InvalidInput(f"{loc}.views.{name} is reserved, choose another name")
            # A target is a whole path, which the check of a pattern does not need to know.
            views[name] = _routed(pattern, f"{loc}.views.{name}", common)
        base, content = _captured(row, loc, known[row["rendered"]].address)
        strings = [_routed(x, f"{loc}.strings", {"lang"}) for x in _texts(row["strings"], f"{loc}.strings")] if "strings" in row else ()
        texts = {k: _texts(row[k], f"{loc}.{k}") if k in row else () for k in ("generated", "includes", "outside")}
        if any("{path}" not in x for x in texts["includes"]):
            raise InvalidInput(f"{loc}.includes expected {{path}} where the name of the file stands")
        yield Site(row["id"], row["source"], row["rendered"], tuple(found), _pairs(row.get("languages", {}), f"{loc}.languages", languages), views, base, content, tuple(strings), texts["generated"],
                   _patterns(row["own"], f"{loc}.own") if "own" in row else (), _pairs(row.get("variables", {}), f"{loc}.variables"), texts["includes"], texts["outside"],
                   tuple(_omissions(row.get("omissions", []), f"{loc}.omissions", views)))


def _captured(row, loc, address):
    """Address of captured pages and the element that holds their text."""
    base, content = row.get("base", address or "/"), row.get("content")
    if not isinstance(base, str) or not re.fullmatch(r"(?:https?://[^\s/?#@]+)?/(?:[^\s?#]*)", base):
        raise InvalidInput(f"{loc}.base expected a path such as /docs/ or an address such as https://help.example/docs/")
    if content is not None:
        try:
            if not isinstance(content, str):
                raise InvalidInput("expected a selector")
            Page("").select(content)
        except InvalidInput as error:
            raise InvalidInput(f"{loc}.content {error}") from None
    return base, content


def _ways(rows, loc, *, alone, apart):
    """`alone` allows a file that holds its original itself, `apart` the same path on both sides, because the versions lie in a folder of their own."""
    if not isinstance(rows, list) or not 1 <= len(rows) <= 1024:
        raise InvalidInput(f"{loc} expected 1 to 1024 tables with from and to")
    for index, row in enumerate(rows):
        where = f"{loc}[{index}]"
        _table(row, where, ("to",) if alone else ("from", "to"), ("from",) if alone else ())
        way = Way(_routed(row["to"], f"{where}.to"), _routed(row["from"], f"{where}.from") if "from" in row else "")
        if single := missing_fields(way):
            raise InvalidInput(f"{where} uses {{{min(single)}}} on one side only, so a version could not be matched with its original")
        if not apart and way.version == way.written and "lang" not in routes.fields(way.version):
            raise InvalidInput(f"{where} names the same file twice, use {{lang}} where the paths differ")
        yield way


def _exceptions(rows, loc, languages):
    if not isinstance(rows, list) or len(rows) > 256:
        raise InvalidInput(f"{loc} expected at most 256 tables")
    seen = set()
    for index, row in enumerate(rows):
        where = f"{loc}[{index}]"
        _table(row, where, ("id", "reason"), ("pages", "headings", "texts", "languages", "kinds"))
        if _name(row["id"], where + ".id").casefold() in seen:
            raise InvalidInput(f"{where}.id duplicate identifier")
        seen.add(row["id"].casefold())
        if not isinstance(row["reason"], str) or not row["reason"].strip():
            raise InvalidInput(f"{where}.reason expected the reason why the version differs")
        if not row.keys() & {"headings", "texts", "kinds"}:
            raise InvalidInput(f"{where} expected headings, texts or kinds, so that it does not cover everything")
        kinds = _names(row["kinds"], f"{where}.kinds") if "kinds" in row else ()
        if unknown := set(kinds) - set(DIFFERENCES):
            raise InvalidInput(f"{where}.kinds has no kind {min(unknown)}, expected one of {', '.join(DIFFERENCES)}")
        yield Exemption(row["id"], " ".join(row["reason"].split()), _patterns(row["pages"], f"{where}.pages") if "pages" in row else ("**",),
                        *(_texts(row[k], f"{where}.{k}") if k in row else () for k in ("headings", "texts")), _names(row["languages"], f"{where}.languages", languages, "language") if "languages" in row else (), kinds)


def with_translations(project: Project, rows: Sequence[Mapping[str, Any]]) -> Project:
    """The project as if these descriptions of versions stood in its file."""
    return replace(project, translations=tuple(_translations({"translations": [dict(x) for x in rows]}, project.sources, project.languages, project.terms)))


def _translations(data, sources, languages, terms):
    known = {s.id: s for s in sources}
    for loc, row in _records(data, "translations", ("id", "source"), TRANSLATION_OPTIONS) if data.get("translations", []) != [] else ():
        versions = row.get("versions", row["source"])
        for name, value in (("source", row["source"]), ("versions", versions)):
            if value not in known:
                raise InvalidInput(f"{loc}.{name} unknown source")
            if known[value].role not in ("publication", "translation", "behavior"):
                raise InvalidInput(f"{loc}.{name} expected a source with the role publication, translation or behavior")
        original = row.get("original", languages[0])
        if original not in languages:
            raise InvalidInput(f"{loc}.original expected one of {', '.join(languages)}")
        others = tuple(x for x in languages if x != original)
        chosen = _names(row["languages"], f"{loc}.languages", others, "language") if "languages" in row else others
        if not chosen:
            raise InvalidInput(f"{loc}.languages expected a second language of the project")
        if not row.keys() & {"pages", "catalogs"}:
            raise InvalidInput(f"{loc} expected pages or catalogs")
        pages, catalogs = (tuple(_ways(row[k], f"{loc}.{k}", alone=k == "catalogs", apart=versions != row["source"])) if k in row else () for k in ("pages", "catalogs"))
        if len(chosen) > 1 and (same := next((w.version for w in (*pages, *catalogs) if "lang" not in routes.fields(w.version)), None)):
            raise InvalidInput(f"{loc} {same} would hold {' and '.join(chosen[:2])}, use {{lang}} in it")
        names = _pairs(row.get("names", {}), f"{loc}.names", languages)
        if len({names.get(x, x) for x in languages}) < len(languages):
            raise InvalidInput(f"{loc}.names gives two languages the same name")
        fallback = _pairs(row.get("fallback", {}), f"{loc}.fallback", chosen)
        if wrong := next((k for k, v in fallback.items() if v not in languages or v == k), None):
            raise InvalidInput(f"{loc}.fallback.{wrong} expected another language of the project")
        labels = []
        for index, item in enumerate(row.get("labels", [])):
            _table(item, f"{loc}.labels[{index}]", ("source", "path"))
            if item["source"] not in known:
                raise InvalidInput(f"{loc}.labels[{index}].source unknown source")
            common = set.intersection(*(set(routes.fields(w.written)) for w in pages)) if pages else set()
            labels.append(Labels(item["source"], _routed(item["path"], f"{loc}.labels[{index}].path", {"lang", *common} - {"page"})))
            if "lang" not in routes.fields(item["path"]):
                raise InvalidInput(f"{loc}.labels[{index}].path expected {{lang}}")
        review = row.get("review", False)
        if type(review) is not bool:
            raise InvalidInput(f"{loc}.review expected boolean")
        base, content = _captured(row, loc, known[versions].address)
        yield Translation(row["id"], row["source"], versions, original, chosen, others, pages, catalogs, names, fallback, tuple(labels), _pairs(row.get("variables", {}), f"{loc}.variables"), base, content,
                          tuple(_exceptions(row.get("exceptions", []), f"{loc}.exceptions", chosen)), terms, review)


def _change(data, ids):
    row = _table(data.get("change", {}), "change", (), ("claims", "extract", "compare", "comment"))
    claims = _texts(row["claims"], "change.claims") if "claims" in row else ()
    for path in claims:
        _root(Path(), path, "change.claims")
    for key in ("compare", "comment"):
        if type(row.get(key, False)) is not bool:
            raise InvalidInput(f"change.{key} expected boolean")
    return Checks(claims, (_names(row["extract"], "change.extract", ids) if row["extract"] != [] else ()) if "extract" in row else None, row.get("compare", False), row.get("comment", False))


def _gate(data):
    if "gate" not in data:
        return None
    row = _table(data["gate"], "gate", (), ("new", "questions", "tables", "enabled"))
    new = _table(row.get("new", {}), "gate.new", (), SEVERITIES)
    limits = {f"new.{k}": v for k, v in new.items()} | {k: row[k] for k in ("questions", "tables") if k in row}
    for name, value in limits.items():
        if type(value) is not int or value < 0:
            raise InvalidInput(f"gate.{name} expected a whole number of 0 or more")
    if type(row.get("enabled", True)) is not bool:
        raise InvalidInput("gate.enabled expected boolean")
    if not limits:
        raise InvalidInput("gate has no limit, so everything would pass. Name one, or remove the table")
    return Gate(tuple((k, new[k]) for k in SEVERITIES if k in new), row.get("questions"), row.get("tables"), row.get("enabled", True))


def _judge(data):
    enabled = _table(data.get("judge", {}), "judge", (), ("enabled",)).get("enabled", True)
    if type(enabled) is not bool:
        raise InvalidInput("judge.enabled expected boolean")
    return enabled


def _validate(data, base, state_dir):
    _table(data, "project", ("schema", "project", "languages", "as_of", "sources"),
           ("rules", "terms", "figures", "registries", "internal", "references", "examples", "sites", "translations", "change", "gate", "judge", "access", "state", "reports"))
    if type(data["schema"]) is not int or data["schema"] != 1:
        raise InvalidInput("unsupported schema, expected 1")
    name = _name(data["project"], "project")
    languages = _names(data["languages"], "languages")
    if any(not re.fullmatch(r"[a-zA-Z]{2,8}(-[a-zA-Z0-9]{1,8})*", lang) for lang in languages):
        raise InvalidInput("languages expected language tags")
    instant = data["as_of"]
    if not isinstance(instant, str) or not re.fullmatch(r"[0-9]{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", instant):
        raise InvalidInput("as_of expected UTC timestamp ending in Z")
    try:
        as_of = datetime.fromisoformat(instant)
    except ValueError:
        raise InvalidInput("as_of invalid UTC date or time") from None
    access = _table(data.get("access", {}), "access", (), asdict(Access()))
    for key, value in access.items():
        if value is not False:
            raise InvalidInput(f"access.{key} only false is permitted")

    state = _root(base, data.get("state", ".kazproof"), "state")
    if state_dir is not None:
        if not state_dir.is_absolute() or ".." in state_dir.parts or state_dir.drive.startswith("\\"):
            raise InvalidInput("state override requires an absolute local directory")
        state = state_dir
    reports = _root(base, data.get("reports", "reports"), "reports")
    roots = [("state", state), ("reports", reports)]
    sources = []
    committed = []
    for loc, row in _records(data, "sources", ("id", "kind", "role"), SOURCE_OPTIONS):
        if row["kind"] not in KINDS:
            raise InvalidInput(f"{loc}.kind expected files, html, git, live or feed")
        live, feed = row["kind"] == "live", row["kind"] == "feed"
        elsewhere = "elsewhere" in row
        _table({k: v for k, v in row.items() if k in ("root", *FOLDER_OPTIONS, *LIVE_OPTIONS, *FEED_OPTIONS)}, loc, ("address",) if live else ("scopes",) if feed else ("elsewhere",) if elsewhere else ("root",),
               LIVE_OPTIONS if live else ("root", *FEED_OPTIONS) if feed else FOLDER_OPTIONS if elsewhere else ())
        if _name(row["role"], loc + ".role") not in QUESTIONS:
            raise InvalidInput(f"{loc}.role unsupported role")
        if live:
            sources.append(Source(row["id"], "live", base, row["role"], **_options(row, loc, languages), **_live(row, loc)))
            continue
        if elsewhere:
            sources.append(Source(row["id"], row["kind"], None, row["role"], **_options(row, loc, languages), **_elsewhere(row, loc)))
            continue
        more = _feed(row, loc) if feed else {}
        if feed and "root" not in row:
            sources.append(Source(row["id"], "feed", base, row["role"], **_options(row, loc, languages), **more))
            continue
        whole = row["kind"] == "git" and row["root"] == "."
        root = base if whole else _root(base, row["root"], loc + ".root")
        (committed if row["kind"] == "git" else roots).append((loc + ".root", root))
        sources.append(Source(row["id"], row["kind"], root, row["role"], **_options(row, loc, languages), **more))

    ids = {source.id for source in sources}
    rules = []
    graphs = {}
    edges = 0
    fields = ("id", "question", "within", "authority", "targets", "require_approval")
    for loc, row in _records(data, "rules", fields) if "rules" in data else ():
        question = _name(row["question"], loc + ".question")
        if question not in QUESTIONS:
            raise InvalidInput(f"{loc}.question unsupported question")
        scope = _name(row["within"], loc + ".within")
        authority = _names(row["authority"], loc + ".authority", ids)
        targets = _names(row["targets"], loc + ".targets", ids)
        if type(row["require_approval"]) is not bool:
            raise InvalidInput(f"{loc}.require_approval expected boolean")
        edges += len(targets) * len(authority)
        if edges > 65536:
            raise InvalidInput("rules exceed 65536 precedence edges")
        graph = graphs.setdefault((question, scope), TopologicalSorter())
        for target in targets:
            graph.add(target, *authority)
        rules.append(Rule(row["id"], question, scope, authority, targets, row["require_approval"]))
    try:
        for graph in graphs.values():
            graph.prepare()
    except CycleError:
        raise InvalidInput("rules precedence cycle within question and scope") from None
    _directories(base, roots, committed)
    age = _table(data.get("figures", {}), "figures", (), ("max_age_days",)).get("max_age_days")
    if age is not None and (type(age) is not int or not 1 <= age <= 36500):
        raise InvalidInput("figures.max_age_days expected a number of days from 1 to 36500")
    terms = _terms(data, languages)
    return Project(1, name, languages, as_of, tuple(sources), tuple(rules), Access(), state, reports, terms, age,
                   tuple(_registries(data, ids)), tuple(_internal(data)), tuple(_references(data, ids)), tuple(_examples(data, ids)), tuple(_sites(data, sources, languages)), tuple(_translations(data, sources, languages, terms)), change=_change(data, ids), gate=_gate(data), judge=_judge(data), apart=data.get("translations") == [])


def parse_project(raw: bytes, base: Path, *, state_dir: Path | None = None) -> Project:
    """The project that these bytes describe, as if the file stood in the folder `base`."""
    if len(raw) > LIMIT:
        raise InvalidInput("project exceeds 256 KiB")
    try:
        data = tomllib.loads(raw.decode("utf-8-sig"))
    except (ValueError, RecursionError):
        raise InvalidInput("invalid UTF-8 TOML project") from None
    return _validate(data, base, state_dir)


def load_project(config: Path, *, state_dir: Path | None = None, permissions: Path | None = None) -> Project:
    if config.drive.startswith("\\"):
        raise InvalidInput("expected local project file")
    try:
        path = local.settled(config).resolve(strict=True)
        if not path.is_file():
            raise InvalidInput(f"{config.name or 'this'} is a folder, name the project file in it")
        with path.open("rb") as stream:
            raw = stream.read(LIMIT + 1)
    except FileNotFoundError:
        where = f"{config.name} in that folder" if config.is_absolute() else f"{config} here" if config.parent == Path(".") else str(config)
        raise InvalidInput(f"there is no project file {where}. kazproof new FOLDER makes one") from None
    except (OSError, RuntimeError):
        raise InvalidInput("cannot read project file") from None
    project = _as_shown(parse_project(raw, path.parent, state_dir=state_dir))
    if permissions is None:
        return project
    return replace(project, permissions=load_permissions(permissions, project.project, path.parent))


def _as_shown(project: Project) -> Project:
    """A state that was made for others says itself for whom, and which sources they may not know of."""
    for folder in ("", "blobs", "running", "views", "backups"):  # Files that come with a project can be links.
        local.straight(project.state / folder)
    try:
        with (project.state / SHOWN).open("rb") as stream:
            about = json.loads(stream.read(LIMIT + 1))
        return replace(project.without(about["closed"]), shown_to=tuple(about["shown_to"]))
    except (FileNotFoundError, NotADirectoryError):
        return project
    except (OSError, ValueError, KeyError, TypeError):
        raise InvalidInput(f"cannot read {SHOWN} in the state directory. Remove this copy for others, it is made again when it is needed") from None


def doctor(config: Path, *, state_dir: Path | None = None, permissions: Path | None = None) -> dict:
    project = load_project(config, state_dir=state_dir, permissions=permissions)
    return {
        "schema": project.schema, "project": project.project,
        "languages": project.languages, "as_of": project.as_of.isoformat(),
        "sources": [{"id": s.id, "kind": s.kind, "role": s.role} for s in project.sources],
        "rules": [asdict(rule) for rule in project.rules],
        "access": asdict(project.access), "acquired": False,
        **({key: [{k: str(v) if isinstance(v, Decimal) else v for k, v in {**asdict(rule), "until": rule.until.isoformat()}.items()} for rule in rules]
            for key, rules in (("permissions", project.permissions.network), ("sharing", project.permissions.sharing), ("assistance", project.permissions.assistance), ("execution", project.permissions.execution))} if project.permissions else {}),
    }
