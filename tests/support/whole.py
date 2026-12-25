"""Hold the window against the console: what each button runs, what it changes, and what a person can reach.

Nothing here believes what somebody wrote down about a button. Its action is called with requests made of its own schema, and a
stand-in for the console notes the commands. Nothing is started, sent or changed on this computer meanwhile, see `Watch`.
"""
from __future__ import annotations

import argparse
from collections.abc import Collection, Iterable, Iterator, Mapping
from contextlib import contextmanager, redirect_stderr
import copy
from dataclasses import dataclass, field
from functools import cache
import io
from itertools import combinations
import os
from pathlib import Path
import random
import re
import sys
import tempfile
import threading
import time
from typing import Any, NamedTuple
from unittest.mock import patch
from urllib.request import url2pathname

from commands import commands
from kazproof.domain.errors import InvalidInput
from kazproof.interfaces import cli
from kazproof.interfaces.window.actions import PROJECT, Action
from kazproof.interfaces.window.jobs import failure
from kazproof.interfaces.window.server import Window
from support.script import HOLE, Page, Script

TRIES, QUIET = 600, 100  # requests to one action, and how many of them may show nothing new
RECORD = re.compile(r"([a-z]+):[0-9a-f]{8,}")
LATE = 5.0  # seconds that a thread of an answer may still work until it is told as work


class Run(NamedTuple):
    """How a command was called. An option can turn one that reads into one that writes, so it belongs to the call."""

    command: str
    trial: bool = False  # only with --dry-run
    given: frozenset[str] = frozenset()  # the options and names that a call can also leave out


# Nothing leaves this place ---------------------------------------------------------------------------------------------

class Closed(PermissionError):
    """An action wanted to do something to this computer."""


class Watch:
    """While it is open, no program starts, nothing is sent, no folder of the person is listed, and nothing is written outside of the temporary folder.

    `written` tells what was written below `base`, `opened` which databases there were opened for writing, also if nothing was written then, and
    `refused` what was not allowed. `started` holds the programs that should have started. At the end it waits for the threads that began meanwhile,
    because they could still change something. `lasting` names those that did not end.
    """

    STARTS = ("subprocess.Popen", "os.system", "os.exec", "os.spawn", "os.posix_spawn", "os.startfile", "os.startfile/2", "webbrowser.open")
    SENDS = ("socket.connect", "socket.sendto", "socket.getaddrinfo", "winreg.CreateKey", "winreg.SetValue", "winreg.DeleteKey", "winreg.DeleteValue")
    VERSION = re.compile(r"""("[^"]*"|\S+) --(version|list-langs)""")  # the only question to a program that changes nothing for sure
    CALLS = re.compile(r"CoCreateInstance|ShellExecute|CreateProcess|WinExec|RegSet|RegDelete|RegCreate|SendMessage|CreateSymbolicLink|CreateFile|DeleteFile|MoveFile")
    PATHS = {"os.mkdir": 1, "os.remove": 1, "os.rmdir": 1, "os.truncate": 1, "os.rename": 2, "os.link": 2, "os.symlink": 2, "os.chmod": 1}
    WRITES = os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC | os.O_APPEND
    current: Watch | None = None
    hooked = False

    def __init__(self, base: Path):
        self.base, self.temp = _plain(base), _plain(tempfile.gettempdir())
        self.open = [self.temp, *(_plain(p) for p in (*sys.path, sys.prefix, sys.base_prefix, Path(cli.__file__).parents[1]) if p)]
        self.written: list[str] = []
        self.opened: list[str] = []
        self.refused: list[str] = []
        self.started: list[str] = []
        self.lasting: list[str] = []

    def _refuse(self, what: str) -> None:
        self.refused.append(what)
        raise Closed(what)

    def hear(self, event: str, args: tuple[Any, ...]) -> None:
        if event in self.STARTS:
            words = args[1] if event == "subprocess.Popen" else args[0]
            line = words if isinstance(words, str) else " ".join(f'"{x}"' if " " in x else x for x in map(os.fsdecode, words)) if isinstance(words, (list, tuple)) else repr(words)
            if event != "subprocess.Popen" or not self.VERSION.fullmatch(line):
                self.started.append(line[:200])
            raise Closed(f"{event} {line[:200]}")
        elif event in self.SENDS:
            self._refuse(f"{event} {args[0]!r:.200}")
        elif event == "sqlite3.connect":
            self._connected(os.fsdecode(args[0]))
        elif event == "ctypes.dlsym" and self.CALLS.match(str(args[1])):
            self._refuse(f"{event} {args[1]}")
        elif event == "open":
            path, mode, flags = args
            if any(x in mode for x in "wax+") if isinstance(mode, str) else isinstance(flags, int) and flags & self.WRITES:
                self._changed(path)
        elif event in ("os.listdir", "os.scandir"):
            if not isinstance(args[0], int) and not (_plain(args[0] or ".") + os.sep).startswith(tuple(p + os.sep for p in self.open)):
                self._refuse(f"list {_plain(args[0] or '.')}")
        elif event in self.PATHS:
            count = self.PATHS[event]
            folders = args[-count:] if event != "os.truncate" else (-1,)  # On Linux a name can belong to an open folder, for example when a whole folder is removed.
            for path, folder in zip(args[:count], folders if len(folders) == count else folders * count, strict=True):
                self._changed(_beside(path, folder), event)

    def _connected(self, name: str) -> None:
        """A command that writes opens the state for it before it looks whether there is something to do."""
        place, _, how = name.partition("?")
        path = _plain(url2pathname(place.removeprefix("file:"))) if place.startswith("file:") else _plain(place)
        if path.startswith(self.base + os.sep) and "mode=ro" not in how.split("&"):
            self.opened.append(path[len(self.base) + 1:].replace(os.sep, "/"))

    def _changed(self, path: Any, event: str = "open") -> None:
        if isinstance(path, int) or event == "os.mkdir" and os.path.isdir(path):  # Both change nothing.
            return
        name = _plain(path)
        if name.startswith(self.base + os.sep):
            self.written.append(name[len(self.base) + 1:].replace(os.sep, "/"))
        elif not name.startswith(self.temp + os.sep) and "__pycache__" not in name and name not in (_plain(os.devnull), os.devnull):
            self._refuse(f"write {name}")

    def __enter__(self) -> Watch:
        if not Watch.hooked:
            Watch.hooked = True
            sys.addaudithook(lambda event, args: Watch.current.hear(event, args) if Watch.current else None)
        self.before = set(threading.enumerate())
        Watch.current = self
        return self

    def __exit__(self, *_: object) -> None:
        until = time.monotonic() + LATE
        try:
            while (late := [x for x in threading.enumerate() if x not in self.before]) and time.monotonic() < until:
                late[0].join(max(0.0, until - time.monotonic()))
            self.lasting = [x.name for x in late]
        finally:
            Watch.current = None


def _beside(path: Any, folder: Any) -> Any:
    """The whole path of a name in an open folder. Without a way to tell it, the name stays as it is."""
    if isinstance(path, int) or not isinstance(folder, int) or folder < 0 or os.path.isabs(path):
        return path
    try:
        return os.path.join(os.readlink(f"/proc/self/fd/{folder}"), os.fsdecode(path))
    except OSError:
        return path


def _plain(path: Any) -> str:
    return os.path.normcase(os.path.abspath(os.fsdecode(path)))


# Requests --------------------------------------------------------------------------------------------------------------

GIVEN, LEFT_OUT = "\0given", "\0left out"


class Wish(NamedTuple):
    """What one request has to show: a value of a field, that it is given or left out, or both of that for all fields if there is no name. With `also` it shows two things at once."""

    name: str
    what: Any
    also: Wish | None = None

    def met(self, given: Mapping[str, Any], action: Action) -> bool:
        if self.also is not None and not self.also.met(given, action):
            return False
        if not self.name:
            return all((x in given) == (self.what == GIVEN) for x in _free(action))
        if self.what in (GIVEN, LEFT_OUT):
            return (self.name in given) == (self.what == GIVEN)
        value = given.get(self.name)
        return self.what in value if isinstance(value, list) else value == self.what


def _free(action: Action) -> list[str]:
    return [x for x in action.properties if x not in action.needs and x != "project"]


def wishes(action: Action, told: Mapping[str, Collection[Any]] = {}) -> list[Wish]:
    """Each choice, each box on and off, each free field given and left out, and each value that was told. Chance alone would miss some of them."""
    free = _free(action)
    found = [Wish("", LEFT_OUT), Wish("", GIVEN)] if free else []
    for name, schema in action.properties.items():
        found += [Wish(name, x) for x in (*_choices(schema), *told.get(name, ()))]
        found += [Wish(name, x) for x in (GIVEN, LEFT_OUT)] if name in free else []
    return found


def pairs(action: Action) -> list[Wish]:
    """Every two choices of different fields together."""
    known = {name: [*found, *([LEFT_OUT] if name in _free(action) else [])] for name, schema in action.properties.items() if (found := _choices(schema))}
    return [Wish(a, x, Wish(b, y)) for a, b in combinations(known, 2) for x in known[a] for y in known[b]]


def _choices(schema: Mapping[str, Any]) -> list[Any]:
    inner = schema["items"] if schema["type"] == "array" else schema
    return list(inner.get("enum", (True, False) if schema["type"] == "boolean" else ()))


class Asker:
    """Makes requests that fit the schema of an action. What earlier answers told is used again, first of all what an action of the same area told, as a page does it.

    `told` holds values by name that no answer tells, because a page makes them.
    """

    KEPT = 60  # values of one name, and rows of one area

    def __init__(self, base: Path, told: Mapping[str, Collection[Any]] = {}):
        self.base, self.told = _plain(base), told
        self.places = [str(base), str(base / "project.toml")]
        self.known: dict[str, dict[str, list[Any]]] = {}
        self.rows: dict[str, list[dict[str, Any]]] = {}

    def learn(self, area: str, value: Any, name: str = "") -> None:
        """Remember what an answer told, by the names that stand beside it. Real folders of this computer are left out."""
        if isinstance(value, Mapping):
            row = {str(k): v for k, v in value.items() if isinstance(v, (str, int)) and not isinstance(v, bool) and self._own(v)}
            if len(row) > 1 and len(rows := self.rows.setdefault(area, [])) < self.KEPT and row not in rows:
                rows.append(row)
            for key, inner in value.items():
                self.learn(area, key)
                self.learn(area, inner, str(key))
        elif isinstance(value, (list, tuple)):
            for inner in value:
                self.learn(area, inner, name)
        elif isinstance(value, (str, int)) and not isinstance(value, bool) and self._own(value):
            match = RECORD.fullmatch(value) if isinstance(value, str) else None
            for key in {name, name.removesuffix("s"), *((match[1], "ID") if match else ())} - {""}:
                row = self.known.setdefault(area, {}).setdefault(key, [])
                if value not in row and len(row) < self.KEPT:
                    row.append(value)

    def _own(self, value: Any) -> bool:
        return not isinstance(value, str) or not os.path.isabs(value) or "\n" in value or (_plain(value) + os.sep).startswith(self.base + os.sep)

    def request(self, chance: random.Random, action: Action, fixed: Mapping[str, Any], wish: Wish | None = None) -> dict[str, Any]:
        area, made = action.name.partition(".")[0], self._object(chance, action.name.partition(".")[0], action.schema)
        fitting = [row for rows in ([self.rows.get(area, [])] if chance.random() < 0.75 else self.rows.values()) for row in rows if len(row.keys() & action.properties.keys()) > 1]
        if fitting and chance.random() < 0.6:
            made |= {k: v for k, v in chance.choice(fitting).items() if k in action.properties and "enum" not in action.properties[k]}
        while wish is not None:
            if wish.what in (GIVEN, LEFT_OUT):
                for name in (wish.name,) if wish.name else action.properties:
                    if wish.what == LEFT_OUT and name not in action.needs:
                        made.pop(name, None)
                    elif wish.what == GIVEN and name not in made:
                        made[name] = self._some(chance, area, name, action.properties[name])
            else:
                made[wish.name] = [wish.what] if action.properties[wish.name]["type"] == "array" else wish.what
            wish = wish.also
        return made | {k: v for k, v in fixed.items() if k in action.properties}

    def _object(self, chance: random.Random, area: str, schema: Mapping[str, Any]) -> dict[str, Any]:
        return {k: self._some(chance, area, k, v) for k, v in schema["properties"].items() if k in schema["required"] or chance.random() < 0.4}

    def _some(self, chance: random.Random, area: str, name: str, schema: Mapping[str, Any]) -> Any:
        if "enum" in schema:
            return chance.choice(list(schema["enum"]))
        if schema["type"] == "boolean":
            return chance.random() < 0.5
        if schema["type"] == "array":
            return [self._some(chance, area, name, schema["items"]) for _ in range(chance.choice((1, 1, 1, 2, 0)))]
        if schema["type"] == "object":
            return self._object(chance, area, schema)
        told, kind = f"{name} {schema.get('description', '')}", int if schema["type"] == "integer" else str
        named = self._named(chance, area, [name, name.removesuffix("s"), *re.findall(r"\w+", told)], kind)
        if kind is int:
            return chance.choice(named if named and chance.random() < 0.7 else [1, 2])  # A number that was told is often the usual one.
        usual = self.places if re.search(r"\b(path|folder|file|archive)\b", told) else ["2035-01-01", "2035-01-01T00:00:00Z"] if re.search(r"\b(day|until|end|time)\b", told) else ["word", "claim:0123456789abcdef01234567"]
        return chance.choice(named) if named else chance.choice(usual) if chance.random() < 0.9 else chance.choice([*self.places, "word", "2035-01-01", "1"])

    def _named(self, chance: random.Random, area: str, names: list[str], kind: type) -> list[Any]:
        if self.told.get(names[0]) and chance.random() < 0.5:
            return list(self.told[names[0]])
        areas = [area] if chance.random() < 0.75 else list(self.known)
        for name in names:
            found = [x for a in areas for x in self.known.get(a, {}).get(name, ()) if type(x) is kind]
            if found and chance.random() < 0.75:
                return found
        return []


class Anything:
    """An answer of a command that never ran. It has every member, and its truth is a matter of luck, so that many tries walk each way through an action."""

    def __init__(self, chance: random.Random):
        self._chance = chance

    def _same(self, *_: Any, **__: Any) -> Anything:
        return self

    def __getattr__(self, name: str) -> Any:
        if name.startswith("__"):
            raise AttributeError(name)
        return self

    def __bool__(self) -> bool:
        return self._chance.random() < 0.5

    def _maybe(self, _: Any) -> bool:
        return bool(self)

    def __iter__(self) -> Iterator[Anything]:
        return iter([self] * self._chance.choice((0, 1, 2)))

    def __len__(self) -> int:
        return self._chance.choice((0, 1, 2))

    def __hash__(self) -> int:
        return 1

    def __int__(self) -> int:
        return 1

    def __str__(self) -> str:
        return "anything"

    def __format__(self, _: str) -> str:
        return "anything"

    __index__, __fspath__ = __int__, __str__
    __call__ = __getitem__ = _same
    __eq__ = __ne__ = __lt__ = __le__ = __gt__ = __ge__ = __contains__ = _maybe
    __add__ = __radd__ = __sub__ = __rsub__ = __mul__ = __rmul__ = __truediv__ = __rtruediv__ = __or__ = __ror__ = _same


# What a button runs ----------------------------------------------------------------------------------------------------

@dataclass
class Pressed:
    """What was seen of one action."""

    runs: set[Run] = field(default_factory=set)
    unknown: set[str] = field(default_factory=set)  # words that the console refuses, at each try
    wrote: set[str] = field(default_factory=set)  # files of the project or of the person that were changed
    opened: set[str] = field(default_factory=set)  # databases of the project that were opened for writing
    started: set[str] = field(default_factory=set)  # programs that it wanted to start
    lasting: set[str] = field(default_factory=set)  # threads that went on after the answer
    silent: set[Wish] = field(default_factory=set)  # what no request with an answer showed
    answered: int = 0
    error: str = ""

    @property
    def work(self) -> bool:
        return bool(self.wrote or self.opened or self.started or self.lasting)


@cache
def console() -> dict[str, argparse.ArgumentParser]:
    """Every command by its words."""
    return {name.removeprefix("kazproof "): command for name, _, command in commands(cli.parser())}


def known_commands() -> set[str]:
    return set(console())


def only_reads() -> set[str]:
    """Commands that the program itself offers for the eyes of somebody else. It refuses to write to the state for them, but an option can still name a file to write."""
    return {name for name, command in console().items() if any("--as" in a.option_strings and a.dest == "shown_to" for a in command._actions)}


def named(words: Iterable[str], project: Path | None) -> Run:
    """The command that these words mean, read by the console itself."""
    with redirect_stderr(io.StringIO()) as said:
        try:
            args = cli.resolve([str(project) if w == PROJECT else str(w) for w in words])
        except SystemExit:
            raise InvalidInput(said.getvalue().strip().rpartition("\n")[2]) from None
    command = _command(args)
    free = [a for a in console()[command]._actions if (a.option_strings or a.nargs in ("?", "*")) and a.dest not in ("help", "json", "dry_run")]
    given = {a.option_strings[-1] if a.option_strings else str(a.metavar or a.dest) for a in free if getattr(args, a.dest, a.default) != a.default}
    return Run(command, bool(getattr(args, "dry_run", False)), frozenset(given))


def _command(args: argparse.Namespace) -> str:
    """The words of the command, however deep its group lies."""
    at, found = cli.parser(), []
    while group := next((a for a in at._actions if isinstance(a, argparse._SubParsersAction)), None):
        found.append(getattr(args, group.dest))
        at = group.choices[found[-1]]
    return " ".join(found)


@contextmanager
def _one_parser() -> Iterator[None]:
    """To make the parser takes longer than to use it."""
    with patch.object(cli, "parser", cache(cli.parser)):
        yield


@contextmanager
def _kept(window: Window) -> Iterator[None]:
    """A person at the window whose settings are the same again afterwards."""
    home, file = window.home, window.home.place / "window.json"
    known, unread, problem = copy.deepcopy(home.data), home.unread, home.problem
    before = file.read_bytes() if file.is_file() else None
    try:
        yield
    finally:
        with home.lock:
            if before is None:
                file.unlink(missing_ok=True)
            elif not file.is_file() or file.read_bytes() != before:
                file.write_bytes(before)
            home.known, home.unread, home.problem, home.stamp = known, unread, problem, home._stamp()


def pressed(window: Window, base: Path, project: str, actions: Mapping[str, Action] | None = None, *, told: Mapping[str, Collection[Any]] = {}) -> dict[str, Pressed]:
    """The commands of every action. None of them runs.

    What an action does after a wrong turn is lost, so a command can be missed here. The answers are a matter of luck, so a command can also be
    counted although no real answer ever leads to it.
    """
    found: dict[str, Pressed] = {}
    asker = Asker(base, told)
    with _one_parser(), Watch(base), patch.object(window, "offer", lambda path, name: "token"), patch.object(window, "execute", None):
        for action in (window.actions if actions is None else actions).values():
            seen, idle = found.setdefault(action.name, Pressed()), 0
            understood: set[tuple[str, ...]] = set()
            news: set[tuple[Any, ...]] = set()
            for n, wish in zip(range(TRIES), [*wishes(action, told) * 2, *[None] * TRIES]):
                chance = random.Random(f"{action.name} {n}")
                answer, before = Anything(chance), (len(news), len(seen.unknown))

                def note(place: Path | None, words: list[str], chance=chance, answer=answer) -> Any:
                    head = tuple(str(w) for w in words[:2] if not str(w).startswith("-") and w != PROJECT)
                    try:
                        run = named(words, place)
                    except InvalidInput as problem:
                        seen.unknown.add(f"{' '.join(head)}: {problem}")
                        raise
                    seen.runs.add(run)
                    news.update((run[:2], x) for x in (None, *run.given))
                    understood.add(head)
                    return answer
                window.execute = note
                given = asker.request(chance, action, {"project": project}, wish)
                with _kept(window):
                    try:
                        action.check(given)
                        action.call(window.context(given), given)
                        seen.answered += 1
                    except (Exception, SystemExit) as problem:
                        seen.error = failure(problem)[0]
                idle = 0 if (len(news), len(seen.unknown)) != before else idle + 1
                if wish is None and idle >= QUIET and (seen.answered or seen.runs):
                    break
            seen.unknown = {x for x in seen.unknown if tuple(x.partition(":")[0].split()) not in understood}  # Odd values are refused as well, but not each time.
    return found


# What a button changes -------------------------------------------------------------------------------------------------

def photograph(base: Path) -> dict[str, bytes | None]:
    return {p.relative_to(base).as_posix(): p.read_bytes() if p.is_file() else None for p in base.rglob("*")}


def _put_back(base: Path, before: Mapping[str, bytes | None]) -> None:
    """The project as it was, so that the next request finds the same."""
    now = photograph(base)
    for name in sorted(now.keys() - before.keys(), reverse=True):
        (base / name).rmdir() if now[name] is None else (base / name).unlink()
    for name, data in sorted(before.items()):
        if data is None:
            (base / name).mkdir(exist_ok=True)
        elif now.get(name) != data:
            (base / name).write_bytes(data)


def asked(window: Window, base: Path, project: str, *, tries: int = 80, enough: int = 6, actions: Mapping[str, Action] | None = None, asker: Asker | None = None, seen: Mapping[str, Pressed] = {}, once: bool = False) -> tuple[dict[str, Pressed], set[Run]]:
    """Ask every action that is no work, as the page would, with what earlier answers told, and compare every byte of the project and of the settings.

    It goes on as long as no try has shown that a command which was `seen` only reads. The second value holds the commands that came to their end
    without any change, and without opening the state for it. A command that was refused has shown nothing. With `once`, an action is left alone
    as soon as it was seen at work.
    """
    found: dict[str, Pressed] = {}
    harmless: set[Run] = set()
    asker, execute = asker or Asker(base), window.execute
    quick = [a for a in (window.actions if actions is None else actions).values() if not a.long]
    left = {a.name: wishes(a, asker.told) + pairs(a) for a in quick}
    watch = Watch(base)
    ran: set[Run] = set()  # in this try, all of them
    ended: set[Run] = set()  # and those that came to their end

    def note(place: Path | None, words: list[str]) -> Any:
        run, opened = named(words, place), len(watch.opened)
        ran.add(run)
        told = execute(place, words)
        if len(watch.opened) == opened:
            ended.add(run)
        return told
    before = photograph(base)
    with _one_parser(), patch.object(window, "execute", note):
        for turn in range(4):  # An answer can hold what another action needs.
            for action in quick:
                mine, open_, runs = found.setdefault(action.name, Pressed()), left[action.name], seen.get(action.name, Pressed()).runs
                for n, wish in enumerate([*open_ * 3, *[None] * tries]):
                    if once and mine.work or mine.lasting or turn == 0 and n >= tries // 4 and not mine.answered:
                        break
                    if wish is None and mine.answered >= enough and (mine.work or all(unproven(x, harmless) is None for x in runs)):
                        break
                    if wish is not None and wish not in open_:
                        continue
                    ran.clear()
                    ended.clear()
                    given = asker.request(random.Random(f"{action.name} {turn} {n}"), action, {"project": project}, wish)
                    with _kept(window):
                        with (watch := Watch(base)):
                            try:
                                asker.learn(action.name.partition(".")[0], window.ask(action.name, given))
                                mine.answered += 1
                                open_[:] = [w for w in open_ if not w.met(given, action)]
                            except (Exception, SystemExit) as problem:
                                mine.error = failure(problem)[0]
                        after = photograph(base)
                    changed = {k for k in before.keys() | after.keys() if before.get(k, "") != after.get(k, "")} | set(watch.written) | {x for x in watch.refused if not x.startswith("list ")}
                    mine.wrote |= changed
                    mine.opened |= set(watch.opened)
                    mine.started |= set(watch.started)
                    mine.lasting |= set(watch.lasting)
                    mine.runs |= ran
                    if changed:
                        _put_back(base, before)
                    else:
                        harmless |= ended
                mine.silent = set(open_)
    return found, harmless


# The checks. Each one returns sentences about what is wrong -------------------------------------------------------

def commands_missing(known: Collection[str], seen: Mapping[str, Pressed], console: Mapping[str, str]) -> list[str]:
    """A command that a button runs or that stays in the console for a reason. A trial alone is not the command."""
    buttons: dict[str, list[str]] = {}
    for name, action in sorted(seen.items()):
        for run in action.runs:
            if not run.trial:
                buttons.setdefault(run.command, []).append(name)
    wrong = [f"kazproof {c}: no button runs it, and no reason says why it stays in the console" for c in sorted(known) if c not in buttons and c not in console]
    wrong += [f"kazproof {c}: it is said to stay in the console, and there is no such command" for c in console if c not in known]
    wrong += [f"kazproof {c}: it is said to stay in the console, and {buttons[c][0]} runs it" for c in console if c in buttons]
    wrong += [f"kazproof {c}: the reason is no sentence" for c, why in console.items() if len(why.split()) < 5]
    return wrong + [f"{name}: the console does not understand {words}" for name, action in sorted(seen.items()) for words in sorted(action.unknown)]


def guessed(seen: Mapping[str, Pressed], tried: Iterable[Pressed], untried: Mapping[str, str]) -> list[str]:
    """Commands that a button seems to run, and to which no try with the real console came. The answers that led there may never exist. `untried` names those that the tests must not run."""
    real = {run.command for action in tried for run in action.runs if not run.trial}
    buttons = {run.command: name for name, action in sorted(seen.items(), reverse=True) for run in action.runs if not run.trial}
    wrong = [f"kazproof {c}: {buttons[c]} seems to run it, and no try with the real console came that far" for c in sorted(buttons.keys() - real - untried.keys())]
    return wrong + [f"kazproof {c}: it is said that no try may run it, and {'one did' if c in real else 'no button runs it'}" for c in untried if c in real or c not in buttons]


def names_wrong(script: Script, actions: Mapping[str, Action]) -> list[str]:
    """Every action is used by a page, and every action that a page asks for exists and is asked in the right way.

    Only code counts that a page comes to. Whether a person ever sees the button is not known here.
    """
    wrong, used, aside = [], set(), {}
    alive = script.alive()
    for use in script.uses:
        if use.kind not in ("ask", "start"):
            continue
        if HOLE in use.value:  # The name is put together of what stands somewhere else in the same file.
            forms = [use.value] if use.value.strip(HOLE) else [use.value, *(x for x in script.written(use.module) if "." in x)]
            offered = script.offered(use.module) if use in alive else set()
            fits = {name for form in forms for name in actions if (match := _form(form).fullmatch(name)) and set(match.groups()) <= offered}
            if not fits and use in alive and use.module.name != "app.js":
                wrong.append(f"{use.place}: the name of the action that is asked for cannot be read here. Write it out, or in a list in this file")
        else:
            fits = {use.value} & actions.keys()
            if not fits:
                wrong.append(f"{use.place}: there is no action {use.value}")
        if use in alive:
            used |= fits
        else:
            aside |= {name: use.place for name in fits}
        if use.kind == "ask" and fits and all(actions[x].long for x in fits):
            wrong += [f"{use.place}: {x} is work and has to be started, not asked" for x in sorted(fits)]
    for name in sorted(actions.keys() - used):
        wrong.append(f"{name}: no page uses it. " + (f"Only code asks for it to which no page comes, {aside[name]}" if name in aside else f"A page would ask for it with app.{'start' if actions[name].long else 'ask'}(\"{name}\")"))
    return sorted(set(wrong), key=lambda x: (": no page uses it" in x, x))


def _form(value: str) -> re.Pattern[str]:
    return re.compile("(.+)".join(map(re.escape, value.split(HOLE))))


def changes_wrong(actions: Mapping[str, Action], seen: Mapping[str, Pressed], tried: Mapping[str, Pressed], harmless: Collection[Run], own: Mapping[str, str]) -> list[str]:
    """An action that is only asked changes nothing. `own` names those that keep a setting of the person, and the one file for it."""
    wrong = []
    for name, action in sorted(actions.items()):
        if action.long:
            continue
        found = tried.get(name, Pressed())
        more = sorted((x for x in found.wrote if name not in own or not _part(own[name], x)), key=lambda x: (".kazproof-tmp-" in x, x))
        for what, names in (("changed", more), ("opened for writing", [] if more else sorted(found.opened)), ("wanted to start", sorted(found.started)), ("answered before the end of", sorted(found.lasting))):
            if names:
                wrong.append(f"{name}: it is asked, and it {what} {', '.join(names[:4])}. It has to be started")
        if not found.answered:
            wrong.append(f"{name}: it never gave an answer, so nothing shows that it only reads. {found.error}".rstrip())
        doubts: dict[str, set[str]] = {}
        for run in seen.get(name, Pressed()).runs | found.runs:
            if (doubt := unproven(run, harmless)) is not None:
                doubts.setdefault(f"{run.command} --dry-run" if run.trial else run.command, set()).update(doubt)
        wrong += [f"{name}: it is asked and can run kazproof {' '.join([command, *sorted(more)])}, and no try showed that this only reads" for command, more in sorted(doubts.items())]
    for name in own:
        if name not in actions or actions[name].long:
            wrong.append(f"{name}: it is said to keep a setting, and there is no such action that is asked")
        elif tried.get(name, Pressed()).answered and own[name] not in tried[name].wrote:
            wrong.append(f"{name}: it is said to keep a setting, and it never did")
    return wrong


def unproven(run: Run, harmless: Collection[Run]) -> frozenset[str] | None:
    """Nothing if tries have shown that this call only reads, or else its options without such a try. None of them is named if the command itself is in doubt.

    One try has to show the command with no other options than these, because an option can also be what keeps it from writing.
    """
    same = [x.given for x in harmless if x[:2] == run[:2]]
    if not any(x <= run.given for x in same) and run.command not in only_reads():
        return frozenset()
    return run.given - frozenset().union(*same) or None


def _part(file: str, other: str) -> bool:
    """The file itself, its folder, the file that says whose turn it is to write, or the new state of the file before it takes the place of the old one."""
    folder = file.rpartition("/")[0]
    return other in (file, folder, f"{file}.lock") or other.startswith(f"{folder}/.kazproof-tmp-") and "/" not in other[len(folder) + 1:]


def page_of(address: str, pages: Iterable[Page]) -> Page | None:
    """The page that the frame shows for an address: the longest one that fits. A part that is not known can be any page, so it leads to none for sure."""
    parts, found, sure = address.rstrip("/").split("/"), None, True
    for page in sorted(pages, key=lambda p: p.path.count("/")):
        want = page.path.rstrip("/").split("/")
        if page.path == "/" or len(want) > len(parts):
            fits = page.path == "/" and address == "/"
        else:
            pairs = list(zip(want, parts))
            fits = all(w == ":project" or w == p for w, p in pairs)
            if not fits and all(w == ":project" or w == p or HOLE in p for w, p in pairs) and found is not None:
                sure = False
        if fits:
            found, sure = page, True
    return found if sure else None


def ways_wrong(script: Script) -> list[str]:
    """Every page can be reached by clicks from the first one, every address leads to a page, and no function of a page is left out.

    The frame lists each page that is not hidden, and those of a project as soon as a page of a project is open.
    """
    wrong = [f"{name}: nothing loads this file" for name in script.modules.keys() - script.loaded]
    wrong += [f"{p.module.name}: app.js does not take over the page {p.path}" for p in script.forgotten]
    wrong += [f"{use.place}: no page has the address {use.value.replace(HOLE, '…')}" for use in script.uses if use.kind == "go" and use.value.startswith("/") and page_of(use.value.replace(HOLE, "x"), script.pages) is None]
    first = next((p for p in script.pages if p.path == "/"), None)
    if first is None:
        return [*wrong, "there is no first page with the address /"]
    reached, queue = [first], [first]

    def add(page: Page | None) -> None:
        if page is not None and page not in reached:
            reached.append(page)
            queue.append(page)
    frame = script.leads(None)
    while queue:
        page = queue.pop()
        for use in (*script.leads(page), *frame):
            if use.kind in ("go", "seen"):
                add(page_of(use.value, script.pages))
        for other in script.pages:
            if not other.hidden and (not other.project or page.project):
                add(other)
    wrong += [f"{p.module.name}: no click leads to the page {p.path}" for p in script.pages if p not in reached]
    wrong += [f"{place}: no page comes to {name}, so nobody sees what it shows or does" for place, name in script.idle()]
    twice = {p.path for p in script.pages if sum(q.path == p.path for q in script.pages) > 1}
    wrong += [f"{p}: two pages have this address" for p in sorted(twice)]
    return sorted(set(wrong)) + [f"{p.module.name}: {p.path} is a page of {'a project' if ':project' in p.path else 'no project'} and does not say so" for p in script.pages if p.project != (":project" in p.path)]
