"""Commands, options and their effective defaults, read from Python source without running it.

Understands argparse, click and typer. What only running the program would show is listed as open, never guessed.
"""
from __future__ import annotations

import ast
from collections.abc import Iterable, Iterator, Mapping
from dataclasses import dataclass, field, replace
from decimal import Decimal
import posixpath
import re
from typing import Any

from ..domain.errors import InvalidInput
from .flow import Files, Flow, finish
from .symbolic import (Cases, Class, Ended, Env, External, First, Frame, Function, Given, Opaque, Place, Refusal, Setting, Sink, Test, first, leaves,
                       plain_data)

VERSION = "3"  # Part of every cache key.
WHOLE = 5  # Declaring every command of a program may take so many times the work of following one of them.
LIBRARIES = ("argparse", "click", "typer")
_ENDLESS = 1_000_000


@dataclass(eq=False)
class Option:
    """One option or argument as the program declares it."""

    names: tuple[str, ...]  # empty for a positional argument
    dest: str
    metavar: str | None = None
    takes: str | None = "text"  # int, float, text, path, flag, count or None when unknown
    choices: tuple[Any, ...] | None = None
    default: Any = None
    required: bool = False
    least: int = 1  # values for one use
    most: int = 1
    repeatable: bool = False
    off: tuple[str, ...] = ()  # names that switch it off
    help: str | None = None
    low: Decimal | int | None = None
    high: Decimal | int | None = None
    group: int | None = None  # options of one group exclude each other
    group_required: bool = False
    when: tuple[Test, ...] = ()  # it only exists under these conditions
    ends: bool = False  # it answers by itself, such as --help
    hidden: bool = False
    place: Place | None = None
    open: tuple[str, ...] = ()

    @property
    def positional(self) -> bool:
        return not self.names

    @property
    def name(self) -> str:
        return next((n for n in self.names if n.startswith("--")), self.names[0]) if self.names else self.metavar or self.dest


@dataclass(eq=False)
class Command:
    name: str
    parent: Command | None = None
    aliases: tuple[str, ...] = ()
    help: str | None = None
    options: list[Option] = field(default_factory=list)
    commands: dict[str, Command] = field(default_factory=dict)
    needs_command: bool = False
    dest: str | None = None  # where the chosen subcommand is kept
    fixed: dict[str, Any] = field(default_factory=dict)  # values set for every use of this command
    handlers: list[Function] = field(default_factory=list)
    open: list[str] = field(default_factory=list)  # why the list of options or commands may be incomplete
    shortens: bool = False  # a unique beginning of an option is accepted
    hidden: bool = False
    place: Place | None = None
    dialect: str = "argparse"
    reads: set[str] = field(default_factory=set)
    escapes: bool = False  # all values go somewhere this reader cannot follow
    followed: bool = False  # an execution path from the command to its code is known
    refusals: list[Refusal] = field(default_factory=list)
    notes: list[tuple[tuple[Test, ...], Any]] = field(default_factory=list)

    @property
    def path(self) -> str:
        return f"{self.parent.path} {self.name}" if self.parent else self.name

    @property
    def everything(self) -> Iterator[Command]:
        yield self
        for item in self.commands.values():
            yield from item.everything

    @property
    def chain(self) -> list[Command]:
        return [*(self.parent.chain if self.parent else ()), self]

    def option(self, name: str) -> Option | None:
        return next((o for o in self.options if name in o.names or name in o.off or o.positional and name.strip("<>[]").casefold() in (o.dest.casefold(), (o.metavar or "").casefold())), None)

    def command(self, name: str) -> Command | None:
        return self.commands.get(name) or next((c for c in self.commands.values() if name in c.aliases), None)


@dataclass(eq=False)
class Program:
    root: Command
    names: tuple[str, ...]
    files: frozenset[str] = frozenset()
    complete: bool = True

    @property
    def commands(self) -> list[Command]:
        return list(self.root.everything)


# argparse objects -----------------------------------------------------------------------------------------

@dataclass(eq=False)
class Parser:
    command: Command
    group: int | None = None
    group_required: bool = False


@dataclass(eq=False)
class Subcommands:
    owner: Command


@dataclass(eq=False)
class Namespace:
    root: Command
    at: Command | None = None  # the subcommand this path of execution belongs to

    @property
    def reached(self) -> list[Command]:
        return [*self.at.chain[:-1], *self.at.everything] if self.at else list(self.root.everything)


@dataclass(frozen=True)
class Bound:
    """A method of a library object."""

    owner: Any
    name: str


# click and typer objects ----------------------------------------------------------------------------------

@dataclass(eq=False)
class Declared:
    """A click option or argument that a decorator adds to a function."""

    option: Option


@dataclass(eq=False)
class MakesCommand:
    parent: Command | None
    name: str | None
    named: Mapping[str, Any]
    group: bool = False
    callback: bool = False


@dataclass(eq=False)
class App:
    """A typer application."""

    command: Command


@dataclass(eq=False)
class Settings_:
    """typer.Option(...) or typer.Argument(...)."""

    form: str
    args: list[Any]
    named: Mapping[str, Any]


@dataclass(frozen=True)
class Kind:
    """A click parameter type."""

    takes: str | None
    choices: tuple[Any, ...] | None = None
    low: Any = None
    high: Any = None


def _text(value: Any) -> str | None:
    return value if isinstance(value, str) else None


def _squash(value: Any) -> str | None:
    return " ".join(value.split()) or None if isinstance(value, str) else None


_HARMLESS = {"argcomplete.autocomplete", "shtab.add_argument_to"}
_PARSING = {"__init__", "add_argument", "add_argument_group", "add_mutually_exclusive_group", "add_subparsers", "parse_args", "parse_known_args", "convert_arg_line_to_args",
            "_get_option_tuples", "_parse_optional", "_get_values", "_check_value", "_add_action"}
_METHODS = {"error", "exit", "print_help", "print_usage", "format_help", "format_usage", "get_default", "register"}
_TYPES = {"int": "int", "float": "float", "str": "text", "Decimal": "float", "Path": "path", "bool": None, "PurePath": "path", "FileType": "path", "complex": None}


class Reader(Flow):
    """Executes the declarations of a program symbolically and follows its values into the code behind it."""

    def __init__(self, files: Files):
        super().__init__(files)
        self.roots: list[Command] = []
        self.handling: list[Command] = []  # commands whose code is being followed
        self.spaces: dict[int, Namespace] = {}
        self.groups = 0

    def tracked(self, value: Any) -> bool:
        return isinstance(value, (Parser, Subcommands, Namespace, App, Command)) or super().tracked(value)

    # argparse -------------------------------------------------------------------------------------------

    def call_external(self, callee: External, args: list[Any], named: dict[str, Any], node: ast.Call) -> Any:
        name = callee.name
        if name in ("argparse.ArgumentParser",):
            return self.parser(args, named, node)
        if name == "argparse.FileType":
            return Kind("path")
        if name in ("builtins.vars", "copy.copy", "copy.deepcopy") and args and isinstance(args[0], Namespace):
            if name.endswith("vars"):
                self.escape(args[0])
            return args[0]
        if name == "builtins.getattr" and len(args) > 1 and isinstance(args[0], Namespace):
            if isinstance(args[1], str):
                return self.attribute(args[0], args[1], node)
            self.escape(args[0])
            return Opaque(self.source(node))
        if name == "builtins.setattr" and len(args) == 3 and isinstance(args[0], Namespace) and isinstance(args[1], str):
            self.assign_attribute(args[0], args[1], args[2])
            return None
        if name.startswith("click."):
            return self.click(name[6:], args, named, node)
        if name.startswith("typer."):
            return self.typer(name[6:], args, named, node)
        for value in (*args, *named.values()):
            for item in leaves(value):
                if isinstance(item, Namespace):
                    self.escape(item)
        return Opaque(self.source(node))

    def handed_over(self, name: str, args: list[Any], named: dict[str, Any]) -> None:
        """Code that is not followed can also add options."""
        super().handed_over(name, args, named)
        if name in _HARMLESS:
            return
        for item in leaves([*args, *named.values()]):
            command = item.command if isinstance(item, (Parser, App)) else item.owner if isinstance(item, Subcommands) else item if isinstance(item, Command) else None
            if command is not None:
                command.open.append(f"{name.splitlines()[0][:80]} can change its options")

    def escape(self, space: Namespace) -> None:
        for command in space.reached:
            command.escapes = True

    def parser(self, args: list[Any], named: Mapping[str, Any], node: ast.AST, name: str | None = None, parent: Command | None = None) -> Parser:
        given = args[0] if args else named.get("prog")
        root = Command(name or _text(given) or "", parent, help=_squash(named.get("help")) or _squash(named.get("description")), place=self.place(node),
                       shortens=named.get("allow_abbrev") is not False)
        if named.get("help") == External("argparse.SUPPRESS"):
            root.help, root.hidden = None, True
        if named.get("add_help") is not False:
            root.options.append(Option(("--help", "-h"), "help", takes="flag", most=0, least=0, ends=True, help="show help", place=root.place))
        if named.get("prefix_chars", "-") != "-" or named.get("fromfile_prefix_chars") is not None:
            root.open.append("it uses its own prefix characters")
        parents = named.get("parents", ())
        for item in parents if isinstance(parents, (list, tuple)) else ():
            if isinstance(item, Parser):
                root.options += [o for o in item.command.options if o.dest != "help"]
                root.fixed |= item.command.fixed
            else:
                root.open.append("a parent parser is not known")
        if "**" in named or parents and not isinstance(parents, (list, tuple)):
            root.open.append("some settings are only known when it runs")
        if parent is None:
            self.roots.append(root)
        return Parser(root)

    def attribute(self, owner: Any, name: str, node: ast.AST) -> Any:
        if isinstance(owner, Namespace):
            if name.startswith("__"):
                self.escape(owner)
                return Opaque(name)
            for command in owner.reached:
                command.reads.add(name)
            return self.heap.get((id(owner), name), self.passed(owner, name))
        if isinstance(owner, (Parser, Subcommands, App)):
            return Bound(owner, name)
        if isinstance(owner, Function) and (made := next((m for m in owner.marks if isinstance(m, Command)), None)) is not None:
            return Bound(made, name)
        return Opaque(name)

    @staticmethod
    def passed(owner: Namespace, name: str) -> Any:
        """The value of a namespace that no code has changed."""
        reached = owner.reached
        fixed = [(c, c.fixed[name]) for c in reached if name in c.fixed]
        if fixed and not any(o.dest == name for c in reached for o in c.options):
            if len(fixed) == 1 or owner.at in [c for c, _ in fixed]:
                return next((v for c, v in fixed if c is owner.at), fixed[0][1])
            return Cases(tuple((Test(f"the command is {c.path}", Chosen(c)), v) for c, v in fixed))
        return Given(name)

    def unset(self, name: Any) -> Any:
        if isinstance(name, tuple) and name[0] in self.spaces:
            return self.passed(self.spaces[name[0]], name[1])
        return super().unset(name)

    def space(self, root: Command, at: Command | None = None) -> Namespace:
        made = Namespace(root, at)
        self.spaces[id(made)] = made
        return made

    def chosen(self, test: Test) -> tuple[Namespace, Command] | None:
        """The command that a condition such as `args.command == "export"` selects."""
        for part in (test, *test.parts):
            if isinstance(part.subject, Given) and part.operator == "eq" and isinstance(part.value, str):
                for space in reversed(self.spaces.values()):
                    level = [c for c in ((space.at,) if space.at else space.root.everything) if c.dest == part.subject.dest]
                    if len(level) == 1 and (found := level[0].command(part.value)) is not None:
                        return space, found
        return None

    def branch(self, body: Any, test: Test, frame: Frame, *, keep: bool = True) -> tuple[bool, dict, dict]:
        chosen = self.chosen(test)
        if chosen is None:
            return super().branch(body, test, frame, keep=keep)
        space, command = chosen
        before, space.at = space.at, command
        try:
            with self.inside(command):
                return super().branch(body, test, frame, keep=keep)
        finally:
            space.at = before

    def compared(self, test: Test) -> bool | None:
        """Which subcommand runs is settled while the code of one is followed."""
        return _settled(test, self.handling[-1]) if self.handling else None

    def call(self, callee: Any, args: list[Any], named: dict[str, Any], node: ast.Call) -> Any:
        if isinstance(callee, Bound):
            return self.library(callee.owner, callee.name, args, named, node)
        if isinstance(callee, MakesCommand) and len(args) == 1 and isinstance(args[0], Function):
            return self.decorated(args[0], callee)
        if isinstance(callee, Cases):
            # One function for each command. A condition can also select a command by its name.
            for test, target in callee.items:
                at = test.subject.command if isinstance(test.subject, Chosen) else (self.chosen(test) or (None, None))[1]
                if at is None:
                    self.call(target, args, named, node)
                    continue
                with self.inside(at):
                    self.run(target, [self.space(a.root, at) if isinstance(a, Namespace) else a for a in args], named, node)
            return Opaque(self.source(node))
        if isinstance(callee, Function) and (made := next((m for m in callee.marks if isinstance(m, Command)), None)) is not None and not args:
            self.start(made)
            return None
        if isinstance(callee, Function) and any(isinstance(a, Namespace) for a in args):
            for space in args:
                if isinstance(space, Namespace):
                    (space.at or space.root).followed = True
        if isinstance(callee, Class) and (own := self.derived(callee)) is not None:
            made = self.parser(args, named, node)
            if own:
                made.command.open.append(f"{callee.node.name} replaces {', '.join(sorted(own))} of the parser")
            return made
        result = super().call(callee, args, named, node)
        if isinstance(callee, Opaque):
            self.handed_over(self.source(node), args, named)
        if isinstance(callee, (Opaque, Bound)):
            for item in leaves([*args, *named.values()]):
                if isinstance(item, Namespace):
                    self.escape(item)
        return result

    @staticmethod
    def derived(found: Class) -> set[str] | None:
        """The parts of the parser that a class of the project replaces, or nothing if it is no parser."""
        own: set[str] = set()
        seen: list[Class] = [found]
        for item in seen:
            own |= {n for n in item.scope.names if n in _PARSING}
            for base in item.bases:
                if base == External("argparse.ArgumentParser"):
                    return own
                if isinstance(base, Class) and base not in seen:
                    seen.append(base)
        return None

    def run(self, target: Any, args: list[Any], named: dict[str, Any], node: ast.AST | None = None) -> None:
        """Follow the code behind one command within its own budget."""
        steps, at = self.steps, self.handling[-1]
        state = dict(self.heap)
        if not isinstance(target, Function):
            for item in args:
                if isinstance(item, Namespace):
                    self.escape(item)
            return
        at.followed = True
        tests, self.tests = self.tests, []
        calls, self.calls = self.calls, []
        complete = finish(self, lambda: self.enter(target, args, named, node))
        self.tests, self.calls, self.steps = tests, calls, steps
        self.heap.clear()
        self.heap.update(state)
        if not complete:
            at.escapes = True

    def inside(self, command: Command) -> Any:
        reader = self

        class Follow:
            def __enter__(self) -> None:
                self.sink, reader.sink = reader.sink, command
                reader.handling.append(command)

            def __exit__(self, *_: Any) -> None:
                reader.handling.pop()
                reader.sink = self.sink
        return Follow()

    def library(self, owner: Any, name: str, args: list[Any], named: dict[str, Any], node: ast.Call) -> Any:
        if isinstance(owner, Subcommands) and name == "add_parser":
            title = args[0] if args else named.get("name")
            if not isinstance(title, str):
                owner.owner.open.append("a command has a name that is only known when it runs")
                return Parser(Command("?", owner.owner))
            made = self.parser([], named, node, title, owner.owner)
            aliases = named.get("aliases", ())
            made.command.aliases = tuple(a for a in aliases if isinstance(a, str)) if isinstance(aliases, (list, tuple)) else ()
            made.command.shortens = named.get("allow_abbrev") is not False
            owner.owner.commands[title] = made.command
            return made
        if isinstance(owner, Parser):
            command = owner.command
            if name == "add_argument":
                return self.argument(owner, args, named, node)
            if name in ("add_argument_group", "add_mutually_exclusive_group"):
                if name.startswith("add_m"):
                    self.groups += 1
                    return Parser(command, self.groups, named.get("required") is True)
                return Parser(command, owner.group, owner.group_required)
            if name == "add_subparsers":
                command.dest = _text(named.get("dest"))
                command.needs_command = named.get("required") is True
                return Subcommands(command)
            if name == "set_defaults":
                for key, value in named.items():
                    matching = [o for o in command.options if o.dest == key]
                    for option in matching:
                        option.default = value
                    if not matching:
                        command.fixed[key] = value
                return None
            if name in ("parse_args", "parse_known_args", "parse_intermixed_args"):
                space = self.space(command)
                command.followed = True
                return space if name != "parse_known_args" else (space, Opaque("the rest"))
            if name not in _METHODS:
                command.open.append(f"{name}() can change its options")
            if name in ("error", "exit"):
                said = args[0] if name == "error" and args else args[1] if len(args) > 1 else named.get("message")
                if name == "error":
                    self.refuse("error", said if isinstance(said, str) else None, node)
                raise Ended
            return Opaque(self.source(node))
        if isinstance(owner, App):
            return self.typer_method(owner, name, args, named, node)
        if isinstance(owner, Command):
            return self.click_method(owner, name, args, named, node)
        return Opaque(self.source(node))

    def argument(self, owner: Parser, args: list[Any], named: Mapping[str, Any], node: ast.AST) -> Any:
        command, place = owner.command, self.place(node)
        if not args and "dest" in named:
            args = [named["dest"]]
        if not args or not all(isinstance(a, str) for a in args) or "**" in named or "*" in named:
            command.open.append(f"{place.path}:{place.start} defines an option that is only known when it runs")
            return Opaque(self.source(node))
        names = tuple(args) if args[0].startswith("-") else ()
        long = next((n for n in names if n.startswith("--")), names[0] if names else args[0])
        dest = _text(named.get("dest")) or (long.lstrip("-").replace("-", "_") if names else args[0])
        action, nargs = named.get("action", "store"), named.get("nargs")
        option = Option(names, dest, _text(named.get("metavar")), default=named.get("default"), required=named.get("required") is True or not names, help=_squash(named.get("help")),
                        group=owner.group, group_required=owner.group_required, when=tuple(self.tests), place=place, takes=None)
        opened = []
        kind = named.get("type")
        if kind is None:
            option.takes = "text"
        elif isinstance(kind, Kind):
            option.takes = kind.takes
        elif isinstance(kind, External):
            option.takes = _TYPES.get(kind.name.rpartition(".")[2])
        elif isinstance(kind, Function):
            option.takes, option.low, option.high = self.custom(kind)
        choices = named.get("choices")
        if choices is not None:
            if isinstance(choices, (list, tuple, dict)) and plain_data(list(choices)):
                option.choices = tuple(choices)
            else:
                opened.append("its choices are only known when it runs")
        if named.get("help") == External("argparse.SUPPRESS"):
            option.help, option.hidden = None, True
        if option.default == External("argparse.SUPPRESS"):
            option.default = None
        if action in ("store_true", "store_false", "store_const", "append_const", "count", "help", "version"):
            option.takes, option.least, option.most = "count" if action == "count" else "flag", 0, 0
            option.repeatable = action in ("count", "append_const")
            option.ends = action in ("help", "version")
            if option.default is None and action in ("store_true", "store_false"):
                option.default = action == "store_false"
        elif action == External("argparse.BooleanOptionalAction"):
            option.takes, option.least, option.most = "flag", 0, 0
            option.off = tuple(f"--no-{n[2:]}" for n in names if n.startswith("--"))
        elif action in ("append", "extend"):
            option.repeatable = True
        elif action != "store":
            opened.append("it uses its own action")
            option.takes, option.least = None, 0
            option.most = _ENDLESS
        if nargs is not None:
            if nargs in ("?", "*", "+", "...", "A...") or nargs == External("argparse.REMAINDER"):
                option.least, option.most = {"?": (0, 1), "*": (0, _ENDLESS), "+": (1, _ENDLESS)}.get(nargs if isinstance(nargs, str) else "", (0, _ENDLESS))
                if not names:
                    option.required = option.least > 0
            elif type(nargs) is int:
                option.least = option.most = nargs
            else:
                opened.append("the number of its values is only known when it runs")
                option.least, option.most = 0, _ENDLESS
        option.open = tuple(opened)
        command.options.append(option)
        return option

    def custom(self, function: Function) -> tuple[str | None, Any, Any]:
        """The limits that a conversion function of the project enforces."""
        steps, tests, calls, sink = self.steps, self.tests, self.calls, self.sink
        self.sink = Sink()
        complete = finish(self, lambda: self.enter(function, [Given("\0value")], {}))
        refused = self.sink.refusals
        self.steps, self.tests, self.calls, self.sink = steps, tests, calls, sink
        node = function.node
        turned = [c.func.id for c in ast.walk(node) if isinstance(c, ast.Call) and isinstance(c.func, ast.Name) and c.func.id in ("int", "float")]
        low, high = limits(refused, "\0value") if complete else (None, None)
        return ({"int": "int", "float": "float"}[turned[0]] if len(set(turned)) == 1 else None), low, high

    # click ------------------------------------------------------------------------------------------------

    def click(self, name: str, args: list[Any], named: dict[str, Any], node: ast.Call) -> Any:
        if name in ("option", "argument"):
            return self.click_parameter(name, args, named, node)
        if name in ("command", "group"):
            return MakesCommand(None, _text(args[0] if args else named.get("name")), named, group=name == "group")
        if name == "version_option":
            return Declared(Option(tuple(a for a in args if isinstance(a, str) and a.startswith("-")) or ("--version",), "version", takes="flag", least=0, most=0, ends=True, help="show the version", place=self.place(node)))
        if name == "Choice" and args:
            return Kind("text", tuple(args[0])) if isinstance(args[0], (list, tuple)) and plain_data(args[0]) else Kind(None)
        if name in ("IntRange", "FloatRange"):
            low, high = (args + [None, None])[:2]
            return Kind("int" if name[0] == "I" else "float", low=named.get("min", low), high=named.get("max", high))
        if name in ("Path", "File"):
            return Kind("path")
        if name in ("UsageError", "BadParameter", "ClickException", "Abort"):
            return Opaque(name)
        return Opaque(self.source(node))

    def click_parameter(self, form: str, args: list[Any], named: dict[str, Any], node: ast.AST) -> Any:
        if not args or not all(isinstance(a, str) for a in args) or "**" in named:
            return Declared(Option((), "?", place=self.place(node), open=("its name is only known when it runs",)))
        words = [a for a in args if not a.startswith("-")]
        names, off = [], []
        for item in (a for a in args if a.startswith("-")):
            on, sep, other = item.partition("/")
            names += [on.strip()] if on.strip() else []
            off += [other.strip()] if sep else []
        long = max((n for n in names if n.startswith("--")), key=len, default=names[0] if names else "")
        dest = words[0].lower() if words else long.lstrip("-").replace("-", "_").lower()
        default = named.get("default")
        flag = named.get("is_flag") is True or bool(off) or isinstance(default, bool) and named.get("type") is None or "flag_value" in named
        option = Option(tuple(names) if form == "option" else (), dest, _text(named.get("metavar")), default=default, help=_squash(named.get("help")), off=tuple(off), place=self.place(node),
                        required=named.get("required", form == "argument" and default is None and named.get("nargs") != -1) is True, repeatable=named.get("multiple") is True,
                        when=tuple(self.tests), hidden=named.get("hidden") is True)
        self.click_kind(option, named.get("type"), default)
        if flag:
            option.takes, option.least, option.most = "flag", 0, 0
            option.default = default if default is not None else False
        if named.get("count") is True:
            option.takes, option.least, option.most, option.repeatable = "count", 0, 0, True
        nargs = named.get("nargs")
        if type(nargs) is int:
            option.least, option.most = (1 if option.required else 0, _ENDLESS) if nargs < 0 else (nargs, nargs)
        variables = named.get("envvar")
        variables = [variables] if isinstance(variables, str) else list(variables) if isinstance(variables, (list, tuple)) else []
        if variables:
            option.default = first(*(Env(v) for v in variables if isinstance(v, str)), option.default)
        if named.get("callback") is not None:
            option.open = (*option.open, "a callback can change it")
        return Declared(option)

    @staticmethod
    def click_kind(option: Option, kind: Any, default: Any) -> None:
        if isinstance(kind, Kind):
            option.takes, option.choices, option.low, option.high = kind.takes, kind.choices, kind.low, kind.high
        elif isinstance(kind, External):
            option.takes = _TYPES.get(kind.name.rpartition(".")[2], {"INT": "int", "FLOAT": "float", "STRING": "text"}.get(kind.name.rpartition(".")[2]))
        elif isinstance(kind, (list, tuple)) and plain_data(kind):
            option.choices = tuple(kind)
        elif kind is None:
            value = next((v for v in leaves(default) if plain_data(v) and v is not None), None)
            option.takes = "int" if type(value) is int else "float" if isinstance(value, Decimal) else "text"
        else:
            option.takes = None

    def decorated(self, function: Function, decorator: Any) -> Any:
        if isinstance(decorator, External) and decorator.name in ("click.command", "click.group"):
            decorator = MakesCommand(None, None, {}, group=decorator.name.endswith("group"))
        if isinstance(decorator, Bound) and isinstance(decorator.owner, Command) and decorator.name in ("command", "group"):
            decorator = MakesCommand(decorator.owner, None, {}, group=decorator.name == "group")
        if isinstance(decorator, Declared):
            function.marks.insert(0, decorator)
        elif isinstance(decorator, MakesCommand):
            return self.make(function, decorator)
        elif isinstance(decorator, Function):
            # A shared decorator of the project, usually a stack of options. A wrapper around the function declares nothing.
            inner = self.enter(decorator, [function], {})
            if isinstance(inner, Function) and inner.node is function.node:
                return inner
        return function

    def make(self, function: Function, maker: MakesCommand) -> Function:
        before, self.path = self.path, function.path
        try:
            return self.made_from(function, maker)
        finally:
            self.path = before

    def made_from(self, function: Function, maker: MakesCommand) -> Function:
        node = function.node
        plain_name = getattr(node, "name", "main").lower().replace("_", "-")
        short = re.sub(r"-(?:command|cmd|group|grp)$", "", plain_name) if maker.named.get("dialect") != "typer" else plain_name
        command = Command(maker.name or short, maker.parent, dialect=maker.named.get("dialect") or "click", place=self.place(node), hidden=maker.named.get("hidden") is True)
        if not maker.name and short != plain_name:
            command.aliases = (plain_name,)
        body = node.body if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) else []
        command.help = _squash(maker.named.get("help")) or (_squash(ast.get_docstring(node)) if body else None)
        if maker.callback and maker.parent is not None:
            command = maker.parent
        command.options.append(Option(("--help",), "help", takes="flag", least=0, most=0, ends=True, help="show help", place=command.place))
        if command.dialect == "typer":
            command.options += self.typer_parameters(function)
        for mark in function.marks:
            if isinstance(mark, Declared):
                if mark.option.dest == "?":
                    command.open.append("an option is only known when it runs")
                else:
                    command.options.append(mark.option)
        command.needs_command = maker.group and maker.named.get("invoke_without_command") is not True
        command.handlers.append(function)
        if maker.parent is None:
            self.roots.append(command)
        elif not maker.callback:
            maker.parent.commands[command.name] = command
        return replace(function, marks=[command])

    def click_method(self, owner: Command, name: str, args: list[Any], named: dict[str, Any], node: ast.Call) -> Any:
        if name in ("command", "group"):
            return MakesCommand(owner, _text(args[0] if args else named.get("name")), named, group=name == "group")
        if name == "add_command" and args:
            made = next((m for m in args[0].marks if isinstance(m, Command)), None) if isinstance(args[0], Function) else None
            title = args[1] if len(args) > 1 else named.get("name")
            if made is None or title is not None and not isinstance(title, str):
                owner.open.append("a command is only known when it runs")
            else:
                made.parent, made.name = owner, title or made.name
                owner.commands[made.name] = made
                self.roots = [r for r in self.roots if r is not made]
            return None
        if name in ("main", ""):
            self.start(owner)
        return Opaque(self.source(node))

    # typer ------------------------------------------------------------------------------------------------

    def typer(self, name: str, args: list[Any], named: dict[str, Any], node: ast.Call) -> Any:
        if name == "Typer":
            command = Command(_text(named.get("name")) or "", help=_squash(named.get("help")), dialect="typer", place=self.place(node),
                              needs_command=named.get("invoke_without_command") is not True)
            command.options.append(Option(("--help",), "help", takes="flag", least=0, most=0, ends=True, help="show help", place=command.place))
            self.roots.append(command)
            return App(command)
        if name in ("Option", "Argument"):
            return Settings_(name.lower(), args, named)
        if name == "run" and args and isinstance(args[0], Function):
            self.make(args[0], MakesCommand(None, None, {"dialect": "typer"}))
            return None
        if name == "Exit":
            return Opaque(name)
        return self.click(name, args, named, node)

    def typer_method(self, owner: App, name: str, args: list[Any], named: dict[str, Any], node: ast.Call) -> Any:
        if name in ("command", "callback"):
            return MakesCommand(owner.command, _text(args[0] if args else named.get("name")), {**named, "dialect": "typer"}, callback=name == "callback")
        if name == "add_typer" and args and isinstance(args[0], App):
            inner = args[0].command
            title = named.get("name", inner.name or None)
            if isinstance(title, str):
                inner.name, inner.parent = title, owner.command
                owner.command.commands[title] = inner
                self.roots = [r for r in self.roots if r is not inner]
            else:
                owner.command.open.append("a group of commands has no fixed name")
            return None
        if name == "":
            self.start(owner.command)
        return Opaque(self.source(node))

    def typer_parameters(self, function: Function) -> list[Option]:
        rules, scope, result = function.node.args, function.closure, []
        names = [*rules.posonlyargs, *rules.args, *rules.kwonlyargs]
        defaults = [*[None] * (len(rules.posonlyargs + rules.args) - len(rules.defaults)), *rules.defaults, *rules.kw_defaults]
        for item, default_node in zip(names, defaults):
            kind, settings = item.annotation, None
            if isinstance(kind, ast.Subscript) and self.source(kind.value).rpartition(".")[2] == "Annotated" and isinstance(kind.slice, ast.Tuple):
                found = [self.value(e, scope) for e in kind.slice.elts[1:]]
                settings = next((f for f in found if isinstance(f, Settings_)), None)
                kind = kind.slice.elts[0]
            text = self.source(kind) if kind is not None else "str"
            if text.rpartition(".")[2] == "Context":
                continue
            default = self.value(default_node, scope) if default_node is not None else Opaque("\0none")
            if isinstance(default, Settings_):
                settings, given = default, default.args[0] if default.args else default.named.get("default", Opaque("\0none"))
                default, words = Opaque("\0none") if given == Opaque("Ellipsis") or given == Opaque("...") else given, settings.args[1:]
            else:
                words = settings.args if settings else []
            absent = default == Opaque("\0none")
            form = settings.form if settings else "argument" if absent else "option"
            base = re.sub(r"^(?:Optional|List|list|Sequence)\[(.*)\]$", r"\1", text.replace("typing.", "").replace(" | None", ""))
            words = [w for w in words if isinstance(w, str)]
            if form == "option" and not any(w.startswith("-") for w in words):
                words = [f"--{item.arg.replace('_', '-')}" + (f"/--no-{item.arg.replace('_', '-')}" if base == "bool" else "")]
            named = {k: v for k, v in (settings.named if settings else {}).items() if k != "default"}
            made = self.click_parameter(form, [item.arg, *words], {**named, "default": None if absent else default, "required": absent, "is_flag": base == "bool"}, item).option
            made.takes = "flag" if base == "bool" else {"int": "int", "float": "float", "str": "text", "Path": "path"}.get(base)
            made.repeatable = bool(re.match(r"(?:typing\.)?(?:List|list|Sequence)\[", text)) and form == "option"
            if form == "argument" and re.match(r"(?:typing\.)?(?:List|list|Sequence)\[", text):
                made.most = _ENDLESS
            made.low, made.high = named.get("min"), named.get("max")
            if (literal_of := re.fullmatch(r"Literal\[(.*)\]", base)):
                try:
                    made.choices, made.takes = tuple(ast.literal_eval(f"[{literal_of[1]}]")), "text"
                except (ValueError, SyntaxError):
                    pass
            elif isinstance(owner := scope.find(base) if base.isidentifier() else None, Class) and any("Enum" in str(getattr(b, "name", "")) for b in owner.bases):
                made.choices, made.takes = tuple(v for v in owner.scope.names.values() if isinstance(v, str)), "text"
                made.default = next((v for k, v in owner.scope.names.items() if isinstance(made.default, str) and made.default in (k, v)), made.default)
            result.append(made)
        return result

    # Execution paths ----------------------------------------------------------------------------------------

    def start(self, root: Command) -> None:
        """Follow the code of every click or typer command. Its parameters are what a person passes."""
        root.followed = True
        for command in root.everything:
            if command.followed and command is not root:
                continue
            for function in command.handlers:
                command.followed = True
                names = [a.arg for a in (*function.node.args.posonlyargs, *function.node.args.args, *function.node.args.kwonlyargs)]
                used = {n.id for n in ast.walk(ast.Module(function.node.body, [])) if isinstance(n, ast.Name)} if not isinstance(function.node, ast.Lambda) else set()
                command.reads |= used & {*names}
                command.escapes |= function.node.args.kwarg is not None
                with self.inside(command):
                    self.run(function, [], {n: Given(n) for n in names})


@dataclass(frozen=True)
class Chosen:
    command: Command


# From readings to programs ----------------------------------------------------------------------------------

def _scripts(files: Files) -> dict[str, str]:
    """Names that a package installs, with the module and function behind each."""
    result = {}
    for path in files.entries:
        if posixpath.basename(path) == "pyproject.toml":
            try:
                data = files.node(path).plain()
            except InvalidInput:
                continue
            tables = [data.get("project", {}).get("scripts", {}) if isinstance(data.get("project"), dict) else {},
                      data.get("tool", {}).get("poetry", {}).get("scripts", {}) if isinstance(data.get("tool"), dict) and isinstance(data["tool"].get("poetry"), dict) else {}]
            for table in tables:
                if isinstance(table, dict):
                    result |= {k: (path, v) for k, v in table.items() if isinstance(v, str) and ":" in v}
    return result


def _module_path(reader: Reader, name: str, near: str) -> str | None:
    return reader.python(name, posixpath.join(posixpath.dirname(near), "_")) or reader.python(name, posixpath.join(posixpath.dirname(near), "src", "_"))


def programs(files: Files, sources: Mapping[str, str]) -> list[Program]:
    """Every command line of the source. `sources` holds the text of each Python file."""
    declaring = [p for p, text in sources.items() if any(re.search(rf"^\s*(?:import|from)\s+{lib}\b", text, re.M) for lib in LIBRARIES)]
    if not declaring:
        return []
    result: list[Program] = []
    seen: set[tuple[str, int]] = set()

    def collect(reader: Reader, complete: bool, names: Iterable[str] = ()) -> None:
        for root in reader.roots:
            if len(reader.roots) == 1:
                root.notes += reader.sink.notes
                root.refusals += reader.sink.refusals
            place = (root.place.path, root.place.start)
            if place in seen or not (root.commands or len(root.options) > 1 or root.handlers):
                continue
            seen.add(place)
            if root.dialect == "typer" and not root.handlers and len(root.commands) == 1:
                only = next(iter(root.commands.values()))  # An application with one command runs it without naming it.
                only.name, only.parent = root.name or only.name, None
                root = only
            chosen = list(dict.fromkeys([*names, *([root.name] if root.name else [])])) or [_stem(root.place.path)]
            root.name = root.name if root.name in chosen and not names else chosen[0]
            result.append(Program(root, tuple(chosen), frozenset(reader.touched), complete))

    for name, (config, target) in sorted(_scripts(files).items()):
        module, _, function = target.partition(":")
        reader = Reader(files)
        path = _module_path(reader, module.strip(), config)
        if path is None:
            continue
        def enter(reader: Reader = reader, path: str = path, function: str = function) -> None:
            found = reader.module(path).names.get(function.split("[")[0].strip())
            if isinstance(found, Function) and not any(isinstance(m, Command) for m in found.marks):
                reader.enter(found, [], {})
        complete = finish(reader, enter, WHOLE)
        for root in reader.roots:
            if root.dialect != "argparse":
                reader.start(root)
        collect(reader, complete, [name])
    order = sorted(declaring, key=lambda p: (posixpath.basename(p) != "__main__.py", '__name__ == "__main__"' not in sources[p] and "__name__ == '__main__'" not in sources[p], p))
    for path in [p for p in sources if posixpath.basename(p) == "__main__.py" and p not in declaring] + order:
        if path in declaring and not re.search(r"ArgumentParser\s*[()]|@[\w.]*\b(?:command|group)\b|\bTyper\s*\(|typer\.run", sources[path]):
            continue
        reader = Reader(files)
        reader.started = path
        complete = finish(reader, lambda: reader.module(path), WHOLE)
        if not any(r.dialect == "argparse" for r in reader.roots) and "ArgumentParser" in sources[path]:
            # Nothing at the top level reaches it. Read each function that creates one.
            for item in list(reader.module(path).names.values()):
                if isinstance(item, Function) and any(isinstance(n, (ast.Name, ast.Attribute)) and getattr(n, "id", getattr(n, "attr", "")) == "ArgumentParser" for n in ast.walk(item.node)):
                    complete &= finish(reader, lambda item=item: reader.enter(item, [], {}), WHOLE)
        for root in reader.roots:
            if root.dialect != "argparse":
                reader.start(root)
        collect(reader, complete, ())
    return result


def _stem(path: str) -> str:
    stem = posixpath.splitext(posixpath.basename(path))[0]
    return posixpath.basename(posixpath.dirname(path)) or stem if stem in ("__main__", "__init__") else stem


# Facts --------------------------------------------------------------------------------------------------------

def _settled(test: Test, command: Command) -> bool | None:
    """Whether a condition such as `args.command == "export"` holds for this command, or nothing if it asks for something else."""
    if isinstance(test.subject, Given) and test.operator in ("eq", "ne", "in", "out"):
        for above, below in zip(command.chain, command.chain[1:]):
            if above.dest == test.subject.dest:
                names = (below.name, *below.aliases)
                wanted = test.value if isinstance(test.value, (list, tuple)) and test.operator in ("in", "out") else (test.value,)
                if all(isinstance(w, str) for w in wanted):
                    return any(w in names for w in wanted) is (test.operator in ("eq", "in"))
    return None


def refusals(command: Command, level: Command | None = None) -> list[Refusal]:
    """When the code of one level stops for this command, without the conditions that hold whenever the command runs."""
    single = lambda t: [x for p in t.parts for x in single(p)] if t.parts else [t]  # noqa: E731
    result = []
    for refusal in (level or command).refusals:
        known = [(t, _settled(t, command)) for test in refusal.tests for t in single(test)]
        if all(holds is not False for _, holds in known):
            result.append(replace(refusal, tests=tuple(t for t, holds in known if holds is None)))
    return result


def limits(found: Iterable[Refusal], dest: str) -> tuple[Any, Any]:
    """The smallest and largest value that the code accepts, from the conditions under which it stops."""
    low = high = None
    for refusal in found:
        if len(refusal.tests) != 1:
            continue
        test = refusal.tests[0]
        head = next(iter(leaves(test.subject)), None)
        if not isinstance(head, Given) or head.dest != dest or not isinstance(test.value, (int, Decimal)) or isinstance(test.value, bool):
            continue
        if test.operator == "gt":
            high = test.value if high is None else min(high, test.value)
        elif test.operator == "lt":
            low = test.value if low is None else max(low, test.value)
        elif test.operator == "ge" and isinstance(test.value, int):
            high = test.value - 1 if high is None else min(high, test.value - 1)
        elif test.operator == "le" and isinstance(test.value, int):
            low = test.value + 1 if low is None else max(low, test.value + 1)
    return low, high


_SAID = {"eq": "is", "ne": "is not", "lt": "is below", "le": "is at most", "gt": "is above", "ge": "is at least", "unset": "is not given", "set": "is given",
         "in": "is one of", "out": "is none of"}


def _named(value: Any, command: Command) -> str | None:
    """How a person calls the value that a condition tests."""
    head = next((v for v in leaves(value)), None)
    if isinstance(head, Given):
        return next((o.name for c in reversed(command.chain) for o in c.options if o.dest == head.dest), None)
    return head.name if isinstance(head, Env) else ".".join(head.keys) if isinstance(head, Setting) and head.keys else None


def _condition(test: Test, command: Command) -> list[Any] | None:
    """Name, operator and value of a condition on the interface."""
    name = _named(test.subject, command)
    if name is None or test.operator not in _SAID or not plain_data(test.value):
        return None
    return [name, test.operator, list(test.value) if isinstance(test.value, tuple) else test.value]


def _said(test: Test, command: Command) -> str:
    found = _condition(test, command)
    if found is None:
        return test.text
    name, operator, value = found
    shown = "" if operator in ("set", "unset") else " " + (", ".join(map(str, value)) if isinstance(value, list) else str(value))
    return f"{name} {_SAID[operator]}{shown}"


def effective(command: Command, option: Option) -> tuple[list[str], list[dict[str, Any]], list[str]]:
    """The order in which values win, the defaults that remain, and what is open.

    A default is `{"value": …}` with its origin `from`, and its condition as text in `when` and as data in `if`.
    """
    order, defaults, opened = [option.name], [], []
    chain: Any = option.default
    if option.default is None or option.default in ([], ()) or isinstance(option.default, (Env, First)) and all(isinstance(v, (Env, Given)) for v in leaves(option.default)):
        behind = [v for _, v in _derived(command, option.dest)]
        if behind:
            best = max(behind, key=_weight)
            if any(not _prefix(b, best) for b in behind):
                opened.append("the code falls back to different values in different places")
            else:
                rest = [v for v in (best.values if isinstance(best, First) else (best,)) if v != Given(option.dest)]
                chain = first(*(option.default.values if isinstance(option.default, First) else (option.default or None,)), *rest)

    def row(value: Any, when: tuple[Test, ...], origin: str = "") -> dict[str, Any]:
        found: dict[str, Any] = {"value": value}
        if when:
            found["when"] = " and ".join(_said(t, command) for t in when)
            found["if"] = [_condition(t, command) for t in when]
        if origin:
            found["from"] = origin
        return found

    def add(value: Any, when: tuple[Test, ...]) -> bool:
        """Returns whether nothing behind this value can apply."""
        if isinstance(value, First):
            return any(add(v, when) for v in value.values)
        if isinstance(value, Cases):
            for test, item in value.items:
                if item == Given(option.dest):
                    continue
                add(item, (*when, test))
            return True
        if isinstance(value, Env):
            order.append(value.name)
            return False
        if isinstance(value, Setting):
            order.append(".".join(value.keys) or "a configuration file")
            if plain_data(value.value) and not isinstance(value.value, dict):
                defaults.append(row(value.value, when, f"{value.path} {'.'.join(value.keys)}"))
                return True
            if value.path is None or not isinstance(value.value, Opaque) or value.value.text != "missing":
                opened.append(f"the value of {order[-1]} is not part of this source")
            return False
        if isinstance(value, Given):
            name = next((o.name for c in reversed(command.chain) for o in c.options if o.dest == value.dest), value.dest)
            order.append(name)
            return False
        if plain_data(value) and not isinstance(value, dict):
            defaults.append(row(value, when))
            return True
        text = value.text if isinstance(value, Opaque) else getattr(value, "name", type(value).__name__)
        opened.append(f"its default is `{text}`" if text else "its default is only known when it runs")
        return True

    if chain is not None and not isinstance(chain, (list, tuple, dict)) or plain_data(chain) and chain is not None:
        add(chain, ())
    return list(dict.fromkeys(order)), defaults, opened


def _related(command: Command, defaults: list[dict[str, Any]]) -> dict[str, list[Any]] | None:
    """The other values of options that a default depends on."""
    names = {t[0] for row in defaults for t in row.get("if", ()) if t}
    found = {o.name: list(o.choices) for c in command.chain for o in c.options if o.name in names and o.choices}
    return found or None


def _derived(command: Command, dest: str) -> list[tuple[Any, Any]]:
    """Values the code builds from this option when it is not given."""
    found = []
    for tests, value in (n for c in command.chain for n in c.notes):
        if isinstance(value, First) and value.values[0] == Given(dest):
            found.append((tests, value))
        elif isinstance(value, Cases) and any(v == Given(dest) for _, v in value.items) and any(t.subject == Given(dest) and t.operator in ("unset", "set") for t, _ in value.items):
            found.append((tests, first(Given(dest), *(v for _, v in value.items if v != Given(dest)))))
    return found


def _weight(value: Any) -> int:
    return sum(1 for _ in leaves(value))


def _prefix(short: Any, long: Any) -> bool:
    left, right = (v.values if isinstance(v, First) else (v,) for v in (short, long))
    return left == right[:len(left)] or short == long


def facts(command: Command, option: Option) -> dict[str, Any]:
    """What the source shows about one option, as plain data. Usual values are left out."""
    order, defaults, opened = effective(command, option)
    low, high = limits((r for c in command.chain for r in refusals(command, c)), option.dest)
    low, high = (option.low if option.low is not None else low), (option.high if option.high is not None else high)
    effect = "read" if option.ends or option.dest in command.reads or any(option.dest in c.reads for c in command.chain) else \
        "unknown" if any(c.escapes for c in command.chain) or not any(c.followed for c in command.chain) else "none found"
    result: dict[str, Any] = {"command": command.path, "name": option.name, "takes": option.takes or "unknown", "effect": effect}
    for key, value in (("names", list(option.names) if len(option.names) > 1 else None), ("off", list(option.off)), ("meaning", option.help), ("purpose", command.help), ("default", defaults),
                       ("related", _related(command, defaults)), ("order", order if len(order) > 1 else None), ("required", option.required or None), ("choices", list(option.choices) if option.choices is not None else None),
                       ("least", low if plain_data(low) else None), ("most", high if plain_data(high) else None), ("repeatable", option.repeatable or None), ("hidden", option.hidden or None),
                       ("only", " and ".join(_said(t, command) for t in option.when) or None), ("metavar", option.metavar),
                       ("excludes", [o.name for o in command.options if o is not option and o.group == option.group] if option.group else None),
                       ("open", [*option.open, *opened])):
        if value is not None and value != []:
            result[key] = value
    return result


def summary(command: Command) -> dict[str, Any]:
    """A command with the names of what it accepts."""
    result: dict[str, Any] = {"command": command.path, "options": sorted(n for o in command.options for n in (*o.names, *o.off)), "arguments": [o.name for o in command.options if o.positional],
                              "path": "followed" if command.followed else "shared" if any(c.followed for c in command.chain) else "none found"}
    for key, value in (("meaning", command.help), ("aliases", list(command.aliases)), ("commands", sorted(command.commands)), ("open", list(dict.fromkeys(command.open))),
                       ("refuses", [{"when": " and ".join(_said(t, command) for t in r.tests) or "always", "error": r.error, **({"message": r.message} if r.message else {})} for r in refusals(command)]),
                       ("hidden", command.hidden or None)):
        if value:
            result[key] = value
    return result
