"""Hold the window against the console: what each button runs, what it changes, and what a person can reach.

Nothing here believes what somebody wrote down about a button. Its action is called with requests made of its own schema, and a
stand-in for the console notes the commands. Nothing is started, sent or changed on this computer meanwhile, see `Watch`.
"""
from __future__ import annotations

from collections.abc import Collection, Iterable, Iterator, Mapping
from contextlib import contextmanager, redirect_stderr
import copy
from dataclasses import dataclass, field
from functools import cache
import io
import os
from pathlib import Path
import random
import re
import sys
import tempfile
from typing import Any
from unittest.mock import patch

from commands import commands
from kazproof.domain.errors import InvalidInput
from kazproof.interfaces import cli
from kazproof.interfaces.window.actions import PROJECT, Action
from kazproof.interfaces.window.jobs import failure
from kazproof.interfaces.window.server import Window
from support.script import HOLE, Page, Script

TRIES, QUIET = 600, 100  # requests to one action, and how many of them may show nothing new
RECORD = re.compile(r"([a-z]+):[0-9a-f]{8,}")
Run = tuple[str, bool]  # a command, and whether it was only tried with --dry-run


# Nothing leaves this place ---------------------------------------------------------------------------------------------

class Closed(PermissionError):
    """An action wanted to do something to this computer."""


class Watch:
    """While it is open, no program starts, nothing is sent, no folder of the person is listed, and nothing is written outside of the temporary folder.

    `written` tells what was written below `base`, and `refused` what was not allowed.
    """

    STARTS = ("subprocess.Popen", "os.system", "os.exec", "os.spawn", "os.posix_spawn", "os.startfile", "os.startfile/2", "webbrowser.open")
    SENDS = ("socket.connect", "socket.sendto", "socket.getaddrinfo", "winreg.CreateKey", "winreg.SetValue", "winreg.DeleteKey", "winreg.DeleteValue")
    CALLS = re.compile(r"CoCreateInstance|ShellExecute|CreateProcess|WinExec|RegSet|RegDelete|RegCreate|SendMessage|CreateSymbolicLink|CreateFile|DeleteFile|MoveFile")
    PATHS = {"os.mkdir": 1, "os.remove": 1, "os.rmdir": 1, "os.truncate": 1, "os.rename": 2, "os.link": 2, "os.symlink": 2, "os.chmod": 1}
    WRITES = os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC | os.O_APPEND
    current: Watch | None = None
    hooked = False

    def __init__(self, base: Path):
        self.base, self.temp = _plain(base), _plain(tempfile.gettempdir())
        self.open = [self.temp, *(_plain(p) for p in (*sys.path, sys.prefix, sys.base_prefix, Path(cli.__file__).parents[1]) if p)]
        self.written: list[str] = []
        self.refused: list[str] = []

    def _refuse(self, what: str) -> None:
        self.refused.append(what)
        raise Closed(what)

    def hear(self, event: str, args: tuple[Any, ...]) -> None:
        if event in self.STARTS or event in self.SENDS:
            self._refuse(f"{event} {args[0]!r:.200}")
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
            for path in args[:self.PATHS[event]]:
                self._changed(path, event)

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
        Watch.current = self
        return self

    def __exit__(self, *_: object) -> None:
        Watch.current = None


def _plain(path: Any) -> str:
    return os.path.normcase(os.path.abspath(os.fsdecode(path)))


# Requests --------------------------------------------------------------------------------------------------------------

class Asker:
    """Makes requests that fit the schema of an action. What earlier answers told is used again, first of all what an action of the same area told, as a page does it."""

    KEPT = 60  # values of one name, and rows of one area

    def __init__(self, base: Path):
        self.base = _plain(base)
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

    def request(self, chance: random.Random, action: Action, fixed: Mapping[str, Any]) -> dict[str, Any]:
        area, made = action.name.partition(".")[0], self._object(chance, action.name.partition(".")[0], action.schema)
        fitting = [row for rows in ([self.rows.get(area, [])] if chance.random() < 0.75 else self.rows.values()) for row in rows if len(row.keys() & action.properties.keys()) > 1]
        if fitting and chance.random() < 0.6:
            made |= {k: v for k, v in chance.choice(fitting).items() if k in action.properties and "enum" not in action.properties[k]}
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
            return chance.choice(named or [1, 2])
        usual = self.places if re.search(r"\b(path|folder|file|archive)\b", told) else ["2035-01-01", "2035-01-01T00:00:00Z"] if re.search(r"\b(day|until|end|time)\b", told) else ["word", "claim:0123456789abcdef01234567"]
        return chance.choice(named) if named else chance.choice(usual) if chance.random() < 0.9 else chance.choice([*self.places, "word", "2035-01-01", "1"])

    def _named(self, chance: random.Random, area: str, names: list[str], kind: type) -> list[Any]:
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
    answered: int = 0
    error: str = ""


def known_commands() -> set[str]:
    return {name.removeprefix("kazproof ") for name, _, _ in commands(cli.parser())}


def only_reads() -> set[str]:
    """Commands that the program itself offers for the eyes of somebody else, because they change nothing."""
    return {name.removeprefix("kazproof ") for name, _, command in commands(cli.parser()) if any("--as" in a.option_strings and a.dest == "shown_to" for a in command._actions)}


def named(words: Iterable[str], project: Path | None) -> Run:
    """The command that these words mean, read by the console itself."""
    with redirect_stderr(io.StringIO()) as said:
        try:
            args = cli.resolve([str(project) if w == PROJECT else str(w) for w in words])
        except SystemExit:
            raise InvalidInput(said.getvalue().strip().rpartition("\n")[2]) from None
    return " ".join(x for x in (args.command, getattr(args, "action", None)) if x), bool(getattr(args, "dry_run", False))


@contextmanager
def _one_parser() -> Iterator[None]:
    """To make the parser takes longer than to use it."""
    with patch.object(cli, "parser", cache(cli.parser)):
        yield


@contextmanager
def _kept(window: Window) -> Iterator[None]:
    """A person at the window whose settings are the same again afterwards."""
    data, file = copy.deepcopy(window.home.data), window.home.place / "window.json"
    before = file.read_bytes() if file.is_file() else None
    try:
        yield
    finally:
        if window.home.data != data or before is not None and (not file.is_file() or file.read_bytes() != before):
            window.home.data = data
            if before is not None:
                file.write_bytes(before)


def pressed(window: Window, base: Path, project: str, actions: Mapping[str, Action] | None = None) -> dict[str, Pressed]:
    """The commands of every action. None of them runs. What an action does after a wrong turn is lost, so a command can be missed here but never invented."""
    found: dict[str, Pressed] = {}
    asker = Asker(base)
    with _one_parser(), Watch(base), patch.object(window, "offer", lambda path, name: "token"), patch.object(window, "execute", None):
        for action in (window.actions if actions is None else actions).values():
            seen, idle = found.setdefault(action.name, Pressed()), 0
            understood: set[tuple[str, ...]] = set()
            for n in range(TRIES):
                chance = random.Random(f"{action.name} {n}")
                answer, before = Anything(chance), (len(seen.runs), len(seen.unknown))

                def note(place: Path | None, words: list[str], chance=chance, answer=answer) -> Any:
                    head = tuple(str(w) for w in words[:2] if not str(w).startswith("-") and w != PROJECT)
                    try:
                        seen.runs.add(named(words, place))
                    except InvalidInput as problem:
                        seen.unknown.add(f"{' '.join(head)}: {problem}")
                        raise
                    understood.add(head)
                    return answer
                window.execute = note
                given = asker.request(chance, action, {"project": project})
                with _kept(window):
                    try:
                        action.check(given)
                        action.call(window.context(given), given)
                        seen.answered += 1
                    except (Exception, SystemExit) as problem:
                        seen.error = failure(problem)[0]
                idle = 0 if (len(seen.runs), len(seen.unknown)) != before else idle + 1
                if idle >= QUIET and (seen.answered or seen.runs):
                    break
            seen.unknown = {x for x in seen.unknown if tuple(x.partition(":")[0].split()) not in understood}  # Odd values are refused as well, but not each time.
    return found


# What a button changes -------------------------------------------------------------------------------------------------

def photograph(base: Path) -> dict[str, bytes | None]:
    return {p.relative_to(base).as_posix(): p.read_bytes() if p.is_file() else None for p in base.rglob("*")}


def asked(window: Window, base: Path, project: str, *, tries: int = 80, enough: int = 6, actions: Mapping[str, Action] | None = None) -> tuple[dict[str, Pressed], set[Run]]:
    """Ask every action that is no work, as the page would, with what earlier answers told, and compare every byte of the project and of the settings.

    The second value holds the commands that ran without any change.
    """
    found: dict[str, Pressed] = {}
    harmless: set[Run] = set()
    asker, execute = Asker(base), window.execute
    quick = [a for a in (window.actions if actions is None else actions).values() if not a.long]
    now: set[Run] = set()

    def note(place: Path | None, words: list[str]) -> Any:
        now.add(named(words, place))
        return execute(place, words)
    before = photograph(base)
    with _one_parser(), patch.object(window, "execute", note):
        for turn in range(4):  # An answer can hold what another action needs.
            for action in quick:
                seen = found.setdefault(action.name, Pressed())
                for n in range(tries if seen.answered < enough else 0):
                    now.clear()
                    given = asker.request(random.Random(f"{action.name} {turn} {n}"), action, {"project": project})
                    with _kept(window):
                        with Watch(base) as watch:
                            try:
                                asker.learn(action.name.partition(".")[0], window.ask(action.name, given))
                                seen.answered += 1
                            except (Exception, SystemExit) as problem:
                                seen.error = failure(problem)[0]
                        after = photograph(base)
                        changed = {k for k in before.keys() | after.keys() if before.get(k, "") != after.get(k, "")} | set(watch.written)
                        changed |= {x for x in watch.refused if not x.startswith((*Watch.STARTS, "list "))}  # To ask a program for its version is no change.
                    seen.wrote |= changed
                    seen.runs |= now
                    if not changed:
                        harmless |= now
                    else:
                        before = photograph(base)
                    if seen.answered >= enough or not seen.answered and n >= tries // 4 and turn == 0:
                        break
    return found, harmless


# The four checks. Each one returns sentences about what is wrong -------------------------------------------------------

def commands_missing(known: Collection[str], seen: Mapping[str, Pressed], console: Mapping[str, str]) -> list[str]:
    """A command that a button runs or that stays in the console for a reason. A trial alone is not the command."""
    buttons: dict[str, list[str]] = {}
    for name, action in sorted(seen.items()):
        for command, trial in action.runs:
            if not trial:
                buttons.setdefault(command, []).append(name)
    wrong = [f"kazproof {c}: no button runs it, and no reason says why it stays in the console" for c in sorted(known) if c not in buttons and c not in console]
    wrong += [f"kazproof {c}: it is said to stay in the console, and there is no such command" for c in console if c not in known]
    wrong += [f"kazproof {c}: it is said to stay in the console, and {buttons[c][0]} runs it" for c in console if c in buttons]
    wrong += [f"kazproof {c}: the reason is no sentence" for c, why in console.items() if len(why.split()) < 5]
    return wrong + [f"{name}: the console does not understand {words}" for name, action in sorted(seen.items()) for words in sorted(action.unknown)]


def names_wrong(script: Script, actions: Mapping[str, Action]) -> list[str]:
    """Every action is used by a page, and every action that a page asks for exists and is asked in the right way."""
    wrong, used = [], set()
    for use in script.uses:
        if use.kind not in ("ask", "start"):
            continue
        if HOLE in use.value:  # The name is put together of what stands somewhere else in the same file.
            forms = [use.value] if use.value.strip(HOLE) else [use.value, *(x for x in script.written(use.module) if "." in x)]
            fits = {name for form in forms for name in actions if (match := _form(form).fullmatch(name)) and set(match.groups()) <= use.module.texts}
            if not fits and use.module.name != "app.js":
                wrong.append(f"{use.place}: the name of the action that is asked for cannot be read here. Write it out, or in a list in this file")
        else:
            fits = {use.value} & actions.keys()
            if not fits:
                wrong.append(f"{use.place}: there is no action {use.value}")
        used |= fits
        wrong += [f"{use.place}: {x} is work and has to be started, not asked" for x in sorted(fits) if use.kind == "ask" and actions[x].long and HOLE not in use.value]
    return sorted(set(wrong)) + [f"{name}: no page uses it" for name in sorted(actions.keys() - used)]


def _form(value: str) -> re.Pattern[str]:
    return re.compile("(.+)".join(map(re.escape, value.split(HOLE))))


def changes_wrong(actions: Mapping[str, Action], seen: Mapping[str, Pressed], tried: Mapping[str, Pressed], harmless: Collection[Run], own: Mapping[str, str]) -> list[str]:
    """An action that is only asked changes nothing. `own` names those that keep a setting of the person, and the one file for it."""
    wrong = []
    for name, action in sorted(actions.items()):
        if action.long:
            continue
        found = tried.get(name, Pressed())
        more = sorted((x for x in found.wrote if name not in own or not _part(own[name], x)), key=lambda x: (".tmp-" in x, x))
        if more:
            wrong.append(f"{name}: it is asked, and it changed {', '.join(more[:4])}. It has to be started")
        if not found.answered:
            wrong.append(f"{name}: it never gave an answer, so nothing shows that it only reads. {found.error}".rstrip())
        for command, trial in sorted(seen.get(name, Pressed()).runs - set(harmless)):
            if command not in only_reads() and not trial:
                wrong.append(f"{name}: it is asked and can run kazproof {command}, and no try showed that this only reads")
    for name in own:
        if name not in actions or actions[name].long:
            wrong.append(f"{name}: it is said to keep a setting, and there is no such action that is asked")
        elif tried.get(name, Pressed()).answered and own[name] not in tried[name].wrote:
            wrong.append(f"{name}: it is said to keep a setting, and it never did")
    return wrong


def _part(file: str, other: str) -> bool:
    """The file itself, its folder, or the new state of the file before it takes the place of the old one."""
    folder = file.rpartition("/")[0]
    return other in (file, folder) or other.startswith(f"{folder}/.tmp-") and "/" not in other[len(folder) + 1:]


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
    """Every page can be reached by clicks from the first one, and every address leads to a page.

    The frame lists each page that is not hidden, and those of a project as soon as a page of a project is open.
    """
    wrong = [f"{p.module.name}: app.js does not take over the page {p.path}" for p in script.forgotten]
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
            add(page_of(use.value, script.pages))
        for other in script.pages:
            if not other.hidden and (not other.project or page.project):
                add(other)
    wrong += [f"{p.module.name}: no click leads to the page {p.path}" for p in script.pages if p not in reached]
    twice = {p.path for p in script.pages if sum(q.path == p.path for q in script.pages) > 1}
    wrong += [f"{p}: two pages have this address" for p in sorted(twice)]
    return sorted(set(wrong)) + [f"{p.module.name}: {p.path} is a page of {'a project' if ':project' in p.path else 'no project'} and does not say so" for p in script.pages if p.project != (":project" in p.path)]
