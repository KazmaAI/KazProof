"""What a source defines on its command line, and which statement of a page talks about which part of it."""
from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass
import difflib
import re
from typing import Any, Protocol

from ..compare.usage import unit_of
from ..domain.records import Claim
from ..domain.wire import digest
from ..extract import commands as lines
from ..extract.interface import VERSION as INTERFACE
from ..extract.interface import Command, Option, Place, Program, effective, facts, programs, summary
from ..extract.languages import folded, key, language
from ..extract.python import Module
from ..extract.quantities import facts as facts_in
from ..extract.regions import Document
from ..extract.structured import Node

VERSION = f"3.{INTERFACE}.{lines.VERSION}"
_OPTION = re.compile(r"(?<![\w-])--?[A-Za-z][\w-]*")
_NAME = re.compile(r"[A-Z][A-Z0-9]*(?:_[A-Z0-9]+)+|[a-z][\w-]*(?:\.[\w-]+)+")
ANY = "*"
_ABOUT = {key(w) for w in """the a an command commands subcommand subcommands option options flag flags reference usage using use cli tool program line arguments parameters and of for with
    أمر الأمر أوامر الأوامر خيار خيارات الخيارات مرجع استخدام الاستخدام أداة الأداة برنامج البرنامج في و""".split()} | {""}


@dataclass(frozen=True)
class Link:
    """The part of an interface that a statement is about. `key` names it for a selector."""

    form: str  # interface or invocation
    key: str
    path: str  # the file that declares the program
    sure: bool = True  # the text names the program, otherwise only the page does


@dataclass(frozen=True)
class Found:
    status: str  # resolved, ambiguous or missing
    detail: str = ""
    observed: Mapping[str, Any] | None = None
    place: Place | None = None
    files: frozenset[str] = frozenset()
    candidates: tuple[str, ...] = ()


class Said(Protocol):
    """The fields of a claim or a statement that a link needs."""

    text: str
    context: tuple[str, ...]
    conditions: tuple[str, ...]
    exceptions: tuple[str, ...]
    language: str


class Snapshot(Protocol):
    entries: Mapping[str, Any]

    def module(self, path: str) -> Module: ...

    def node(self, path: str) -> Node: ...


def label(option: Option) -> str:
    return f"<{option.name}>" if option.positional else option.name


class Interface:
    """All programs of one snapshot."""

    def __init__(self, files: Snapshot, sources: Mapping[str, str]):
        self.programs = programs(files, sources)
        self.commands: dict[str, tuple[Program, Command]] = {}
        self.twins = {n for n, count in Counter(p.root.name for p in self.programs).items() if count > 1}
        self.options: dict[str, list[tuple[Program, Command, Option]]] = defaultdict(list)
        self.variables: dict[str, list[tuple[Program, Command, Option]]] = defaultdict(list)
        for program in self.programs:
            for command in program.commands:
                self.commands.setdefault(command.path, (program, command))
                for option in command.options:
                    for name in (*option.names, *option.off):
                        self.options[name].append((program, command, option))
                    if not option.ends:
                        for name in effective(command, option)[0][1:]:
                            if _NAME.fullmatch(name):
                                self.variables[name].append((program, command, option))

    @property
    def names(self) -> str:
        """Changes when a statement could be about another part than before."""
        return digest([VERSION, sorted([p, [sorted(o.names) for o in c.options], sorted(c.aliases)] for p, (_, c) in self.commands.items()),
                       sorted([v, sorted({c.path for _, c, _ in found})] for v, found in self.variables.items())])

    def named(self, texts: Iterable[str]) -> frozenset[str]:
        """Programs whose name appears in one of the texts."""
        words = {w for text in texts for w in re.findall(r"[\w.-]*\w", text)}
        return frozenset(p.root.name for p in self.programs if words.intersection(p.names))

    # What a selector names -----------------------------------------------------------------------------------

    def describe(self, name: str) -> Found:
        """`records export --days`, `records * --days` for any command, or only a command."""
        words = name.split(" ")
        if words[0] in self.twins:
            return Found("ambiguous", f"several files define a program {words[0]}")
        last = words[-1]
        if last.startswith("-") or last.startswith("<"):
            head = " ".join(words[:-1])
            if words[-2:-1] == [ANY]:
                return self._anywhere(" ".join(words[:-2]), last)
            if head not in self.commands:
                return Found("missing", f"there is no command {head}")
            return self._option(head, last)
        if name not in self.commands:
            return Found("missing", f"there is no command {name}")
        program, command = self.commands[name]
        return Found("resolved", "", summary(command), command.place or program.root.place, program.files)

    def _option(self, head: str, name: str) -> Found:
        program, command = self.commands[head]
        for level in reversed(command.chain):
            option = next((o for o in level.options if name in o.names or name in o.off or o.positional and label(o) == name), None)
            if option is not None:
                return Found("resolved", "", facts(level, option), option.place, program.files)
        unsure = [reason for c in command.chain for reason in c.open]
        if unsure or not program.complete:
            return Found("missing", f"{head} has no option {name} that can be read, {unsure[0] if unsure else 'the program was not read to its end'}")
        observed: dict[str, Any] = {"command": head, "name": name, "absent": True}
        if elsewhere := sorted({c.path for _, c, _ in self.options.get(name, ())}):
            observed["elsewhere"] = elsewhere
        elif close := difflib.get_close_matches(name, [n for c in command.chain for o in c.options for n in o.names], 1, 0.7):
            observed["similar"] = close[0]
        return Found("resolved", "", observed, command.place, program.files)

    def _anywhere(self, head: str, name: str) -> Found:
        found = [(p, c, o) for p, c, o in self.options.get(name, ()) if c.path == head or c.path.startswith(head + " ")]
        program = self.commands[head][0] if head in self.commands else None
        if program is None:
            return Found("missing", f"there is no program {head}")
        if not found:
            unsure = [reason for c in program.commands for reason in c.open]
            if unsure or not program.complete:
                return Found("missing", f"no command of {head} has an option {name} that can be read, {unsure[0] if unsure else 'the program was not read to its end'}")
            observed = {"command": head, "name": name, "absent": True}
            if close := difflib.get_close_matches(name, sorted(self.options), 1, 0.7):
                observed["similar"] = close[0]
            return Found("resolved", "", observed, program.root.place, program.files)
        described = [facts(c, o) for _, c, o in found]
        if len({digest({k: v for k, v in d.items() if k != "command"}) for d in described}) == 1:
            return Found("resolved", "", described[0], found[0][2].place, program.files)
        return Found("resolved", "", {"name": name, "among": described[:50]}, found[0][2].place, program.files)

    def try_command(self, text: str) -> Found:
        """What the parser of the program does with an example."""
        read = lines.lines(text)
        started = [(line, found) for line in read if (found := lines.program_of(line, self.programs))]
        if len(started) != 1:
            return Found("missing", "the example starts no known program" if not started else "the example starts several programs")
        line, (program, at) = started[0]
        if program.root.name in self.twins:
            return Found("ambiguous", f"several files define a program {program.root.name}")
        result = lines.check(line, program, at)
        observed: dict[str, Any] = {"command": result.command.path, "accepted": not result.problems}
        for name, value in (("problems", result.problems), ("lacks", result.lacks), ("open", result.open if not result.problems else []), ("used", result.used)):
            if value:
                observed[name] = value
        return Found("resolved", "", observed, result.command.place or program.root.place, program.files)

    def about(self, form: str, name: str) -> list[str]:
        """Every command and option that evidence with this key tells about."""
        if form == "invocation":
            started = [(line, at) for line in lines.lines(name) if (at := lines.program_of(line, self.programs))]
            if len(started) != 1:
                return []
            line, (program, at) = started[0]
            result = lines.check(line, program, at)
            found = [(level, o) for level in result.command.chain for o in level.options if o.name in result.used]
            return [*(c.path for c in result.command.chain), *(self._key(level, o) for level, o in found)]
        words = name.split(" ")
        if not words[-1].startswith(("-", "<")):
            return [c.path for c in self.commands[name][1].chain] if name in self.commands else []
        if words[-2:-1] == [ANY]:
            head = " ".join(words[:-2])
            places = [(c, o) for _, c, o in self.options.get(words[-1], ()) if c.path == head or c.path.startswith(head + " ")]
            return [x for c, o in places for x in (*(level.path for level in c.chain), self._key(c, o))]
        head = " ".join(words[:-1])
        if head not in self.commands:
            return []
        command = self.commands[head][1]
        option = next(((level, o) for level in reversed(command.chain) for o in level.options if words[-1] in (*o.names, *o.off) or o.positional and label(o) == words[-1]), None)
        return [*(c.path for c in command.chain), self._key(*option)] if option else []

    # What a statement is about -------------------------------------------------------------------------------

    def _command_in(self, text: str, mentioned: frozenset[str] | None = None) -> Command | None:
        """The command that a heading or a piece of code names. Without its program, the page has to name that."""
        words = [w.strip("`\"'.,:()") for w in text.split()]
        best: Command | None = None
        for at in range(len(words)):
            for program in self.programs:
                if words[at] in program.names:
                    command, end = program.root, at + 1
                    while end < len(words) and (inner := command.command(words[end])) is not None:
                        command, end = inner, end + 1
                    if best is None or len(command.chain) > len(best.chain):
                        best = command
        if best is not None:
            return best
        # `export` or `The export command`, if only one program has it.
        rest = [w for w in words if key(w) not in ("the", "command", "commands", "subcommand", key("أمر"), key("الأمر"))]
        found = {id(c): c for p, c in self.commands.values() if (mentioned is None or p.root.name in mentioned) and c.parent and rest and (c.name == rest[-1] or rest[-1] in c.aliases) and [x.name for x in c.chain[1:]][-len(rest):] == rest}
        return next(iter(found.values())) if len(found) == 1 else None

    def topic(self, labels: Sequence[str], mentioned: frozenset[str] | None = None) -> tuple[Command | None, bool]:
        """The command of a section, and whether its heading is about nothing else. `Records retention` only happens to contain a name."""
        for label in reversed(labels):
            command = self._command_in(label, mentioned)
            if command is not None:
                rest = {key(w.strip("`\"'.,:()")) for w in label.split()} - {key(x.name) for x in command.chain} - {key(a) for c in command.chain for a in c.aliases} - _ABOUT
                return command, command.parent is not None or not rest - {key(n) for n in self._program(command).names}
        return None, False

    def _key(self, command: Command, option: Option) -> str:
        return f"{command.path} {label(option)}"

    def link(self, said: Said, codes: Iterable[str], *, form: str = "paragraph", earlier: str | None = None, mentioned: frozenset[str] | None = None) -> list[Link]:
        """Parts of the interface this statement describes. `earlier` is the option that its paragraph spoke about before.

        `mentioned` holds the programs that the page names. Other programs have options of the same name, too.
        """
        codes = list(codes)
        if form == "command":
            found = self.try_command(said.text)
            return [self._invocation(said.text)] if found.status == "resolved" else []
        named = {c for c in codes if self._reference(c)}
        examples = [c for c in codes if " " in c and c not in named and self.try_command(c).status == "resolved" and self._command_in(c) is not None
                    and " ".join(c.split()) not in self.commands]
        if examples:
            return [self._invocation(c) for c in dict.fromkeys(examples)]
        if form == "cell" and " \u203a " in said.text:  # The first cell of a row names its subject.
            label = said.text.partition(" \u203a ")[0]
            codes = [label, *(c for c in codes if c != label)] if label in self.variables or self._command_in(label, mentioned) is not None else codes
        values = self._values(said, codes, mentioned)
        command = next((c for code in codes if not code.startswith("-") and code not in values and (c := self._command_in(code, mentioned))), None)
        spoken_of = certain = command is not None
        if form == "cell" and (subject := said.text.partition(" \u203a ")[0].split(" ")[0]).startswith("-"):  # A row about an option can mention another command.
            shown, sure = self.topic(said.context, mentioned)
            if shown is not None and any(subject in (*o.names, *o.off) for level in shown.chain for o in level.options):
                command, certain = shown, sure
        if command is None:
            command, certain = self.topic(said.context, mentioned)
        option = self._subject(said, codes, command, named) or (earlier if self._speaks_of_values(said) else None)
        if option is not None:
            return self._option_link(option, command, certain, mentioned)
        names = [c for c in codes if c in self.variables]
        for name in names:
            found = [(p, c, o) for p, c, o in self.variables[name] if command is None or c is command or c in command.chain or command in c.chain]
            if len({(c.path, o.dest) for _, c, o in found}) == 1:
                program, inner, chosen = found[0]
                return [Link("interface", self._key(inner, chosen), program.root.place.path, command is not None or program.root.name in (mentioned or ()))]
        if command is not None and certain and self._speaks_of_values(said):
            spoken = {key(w) for w in re.findall(r"[^\W_]+", said.text)}
            fitting = [o for o in command.options if not o.ends and {key(w) for w in re.findall(r"[^\W_]+", o.dest.replace("_", " "))} <= spoken]
            if len(fitting) == 1:
                return [Link("interface", self._key(command, fitting[0]), self._program(command).root.place.path)]
        if spoken_of and command.parent and not names:
            return [Link("interface", command.path, self._program(command).root.place.path)]
        return []

    def _values(self, said: Said, codes: Iterable[str], mentioned: frozenset[str] | None) -> set[str]:
        """What an option of this section accepts. `Allowed: json, export` names no command `export`."""
        command, _ = self.topic(said.context, mentioned)
        names = {*(c for c in codes if c.startswith("-")), *_OPTION.findall(said.text)}
        return {str(v) for c in (command.chain if command else ()) for o in c.options if names & {*o.names, *o.off} for v in o.choices or ()}

    def shares(self, said: Said, name: str) -> list[Link]:
        """A part of a sentence that states a limit or default, for the option that another part names: `at most 9 seats, set with --seats`."""
        found = self.describe(name)
        usage, text = language(said.language).usage, folded(said.text)[0]
        if found.observed is None or "among" in found.observed or "command" not in found.observed or not name.split(" ")[-1].startswith("-"):
            return []
        unit = unit_of(found.observed)
        stated = [f for f in facts_in(said.text, said.language) if f.kind == "number"]
        bounded = any(f.operator in ("le", "ge", "lt", "gt") for f in stated) or any(re.search(p, text) for p in (usage.default, usage.omitted, usage.most, usage.least))
        if len(stated) != 1 or unit is None or stated[0].unit != unit or not bounded:
            return []
        return [Link("interface", name, self.commands[found.observed["command"]][0].root.place.path)]

    def page(self, document: Document, items: Iterable[tuple[Claim, int]]) -> list[tuple[Claim, list[Link]]]:
        """Links of all statements of a page, given in reading order with the number of their block."""
        blocks = document.blocks
        coded = [b.text if b.form == "code" else " ".join(b.text[x:y] for x, y in b.codes) for b in blocks if b.form == "code" or b.codes]
        mentioned = self.named([*coded, *(b.text for b in blocks if b.form in ("heading", "title"))])
        found, earlier = [], {}
        for claim, block in items:
            if claim.disposition == "narrative":
                continue
            extra = claim.extra or {}
            links = self.link(claim, extra.get("codes", ()), form=str(extra.get("form", "paragraph")), earlier=earlier.get(block), mentioned=mentioned)
            names = [last for x in links if x.form == "interface" and (last := x.key.split(" ")[-1]).startswith("-")]
            earlier[block] = names[0] if names else None  # Another subject in between ends it.
            found.append((claim, links))
        whole = {c.parent: x[0].key for c, x in found if c.parent and x and x[0].form == "interface"}
        return [(c, x or (self.shares(c, whole[c.parent]) if c.parent in whole else [])) for c, x in found]

    def _program(self, command: Command) -> Program:
        return self.commands[command.path][0]

    def _invocation(self, text: str) -> Link:
        text = " ".join(text.split())
        line = next(x for x in lines.lines(text) if lines.program_of(x, self.programs))
        return Link("invocation", text, lines.program_of(line, self.programs)[0].root.place.path)

    @staticmethod
    def _speaks_of_values(said: Said) -> bool:
        usage, text = language(said.language).usage, folded(said.text)[0]
        return any(re.search(p, text) for p in (usage.default, usage.required, usage.optional, usage.omitted))

    def _reference(self, code: str) -> bool:
        """`records export --days` or `records export --days N` in a sentence names an option. It is no command to run."""
        read = [(line, found) for line in lines.lines(code) if (found := lines.program_of(line, self.programs))]
        if len(read) != 1:
            return False
        line, (program, at) = read[0]
        command, words = program.root, line.words[at:]
        while words and (inner := command.command(words[0].text)) is not None:
            command, words = inner, words[1:]
        name, sep, value = words[0].text.partition("=") if words else ("", "", "")
        rest = [w.text for w in words[1:] if not w.open] + ([value] if sep and not words[0].open else [])
        return name.startswith("-") and all(lines.stands_for(w) for w in rest)

    def _subject(self, said: Said, codes: list[str], command: Command | None, named: Collection[str] = ()) -> str | None:
        """The option that the sentence is about. An option in a condition, or one with a value, only says when."""
        text = said.text
        places: dict[str, int] = {}
        for match in _OPTION.finditer(text):
            code = next((c for c in codes if match[0] in c and c in text), None)
            if code is not None and not code.startswith("-") and code not in named:
                continue  # Part of the command line of something else.
            if match[0].startswith("--") or code is not None or match[0] in self.options:
                places.setdefault(match[0], match.start())
        if places:
            aside = [p for p in (*said.conditions, *said.exceptions)]
            def rank(name: str) -> tuple[bool, bool, int]:
                valued = any(re.match(rf"{re.escape(name)}(?:\s|=)\S", c) for c in codes)
                return any(name in p for p in aside), valued, places[name]
            return min(places, key=rank)
        row, cell, _ = text.partition(" \u203a ")
        if command is not None and cell and (row.isupper() or row.startswith(("<", "["))):  # `TARGET` in the first column is an argument.
            name = row.strip("<>[]\u2026.").casefold()
            argument = next((o for o in command.options if o.positional and name in ((o.metavar or "").casefold(), o.dest.casefold())), None)
            if argument is not None:
                return label(argument)
        for title in reversed(said.context):
            found = _OPTION.findall(title)
            if found:
                return found[0] if len(found) == 1 or found[0].startswith("--") else next((f for f in found if f.startswith("--")), found[0])
            if self._command_in(title) is not None:
                return None
        if command is not None and (mark := re.search(r"<([\w-]+)>", text)):
            return mark[0] if any(o.positional and label(o) == mark[0] for o in command.options) else None
        return None

    def _option_link(self, name: str, command: Command | None, certain: bool, mentioned: frozenset[str] | None) -> list[Link]:
        if command is None:
            owners = {p.root.name: p for p, _, _ in self.options.get(name, ()) if mentioned is None or p.root.name in mentioned}
            if len(owners) != 1:
                return []
            program = next(iter(owners.values()))
            places = [(c, o) for p, c, o in self.options[name] if p is program]
            if len(places) == 1:
                return [Link("interface", self._key(*places[0]), program.root.place.path, False)]
            return [Link("interface", f"{program.root.name} {ANY} {name}", program.root.place.path, False)]
        program = self._program(command)
        for level in reversed(command.chain):
            option = next((o for o in level.options if name in o.names or name in o.off or o.positional and label(o) == name), None)
            if option is not None:
                return [Link("interface", self._key(level, option), program.root.place.path)]
        inside = [(c, o) for _, c, o in self.options.get(name, ()) if command in c.chain]
        if inside or certain and command.parent is None and command.commands:
            return [Link("interface", self._key(*inside[0]) if len(inside) == 1 else f"{command.path} {ANY} {name}", program.root.place.path)]
        return [Link("interface", f"{command.path} {name}", program.root.place.path)] if certain else []
