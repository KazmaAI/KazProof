"""Read command lines in documents and check them against a known interface. Nothing is run.

Only what the parser of the program would refuse for certain is a problem. Placeholders, variables and shell features stay open.
"""
from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
import difflib
import posixpath
import re
from typing import Any

from .interface import Command, Option, Program, limits, refusals
from .text import squash

VERSION = "5"
SHELLS = ("", "sh", "bash", "shell", "zsh", "console", "terminal", "powershell", "pwsh", "ps1", "bat", "cmd", "text", "txt", "shell-session", "shellsession")
SESSIONS = ("console", "terminal", "shell-session", "shellsession")  # what a terminal shows, with prompts and output
LONGEST = 2000  # characters of one command
MOST = 200  # commands of one sample
_PROMPT = re.compile(r"^\s*(?:\$|%|>|#(?= \w)|PS [^>\n]*>|[A-Za-z]:\\[^>\n]*>|[\w.-]+@[\w.-]+[^$#\n]*[$#])\s+")
_COMMENT = re.compile(r"\s*#")
_PLACEHOLDER = re.compile(r"<[^<>\n]*>|\{[^{}\n]*\}|\[[^\[\]\n]*\]|\$\{?\w+\}?|%\w+%|\$\([^()\n]*\)|`[^`\n]*`|\.{3}|…")
_WRAPPERS = {"sudo": 0, "time": 0, "env": 0, "exec": 0, "nohup": 0, "command": 0, "winpty": 0, "&": 0}
_RUNNERS = {("uv", "run"), ("uvx",), ("pipx", "run"), ("poetry", "run"), ("pdm", "run"), ("hatch", "run"), ("rye", "run"), ("pipenv", "run")}
_PYTHON = re.compile(r"(?:python|py|pypy)[\d.]*(?:\.exe)?$", re.I)


@dataclass(frozen=True)
class Word:
    text: str
    start: int
    end: int
    open: bool = False  # a placeholder, a variable or a pattern of the shell
    optional: bool = False  # written in square brackets


@dataclass(frozen=True)
class Line:
    """One command of an example."""

    words: tuple[Word, ...]
    variables: tuple[tuple[str, str], ...] = ()  # set in front of the command
    start: int = 0
    end: int = 0
    shown: str = ""  # as written, on one line


def _words(text: str, start: int, end: int) -> tuple[list[list[Word]], bool]:
    """Words of each simple command between two positions. Returns whether the quoting is complete."""
    groups: list[list[Word]] = [[]]
    at, complete = start, True
    while at < end:
        char = text[at]
        if char in " \t":
            at += 1
            continue
        if char == "#" and (at == start or text[at - 1] in " \t"):
            break
        separator = re.compile(r"&&|\|\||;;?|\|&?|&(?!>)").match(text, at, end)
        if separator:
            groups.append([])
            at = separator.end()
            continue
        redirect = re.compile(r"(?:\d|&)?(?:>>?|<<<?|<(?![\w-]+>|[\w][\w .:/-]*>))(?:&\d)?\s*").match(text, at, end)
        if redirect:
            at = redirect.end()
            follow = re.compile(r"\"[^\"]*\"|'[^']*'|[^\s|;&]+").match(text, at, end)
            if follow and not redirect[0].rstrip()[-1:].isdigit():
                at = follow.end()
            continue
        first, parts, unknown, optional = at, [], False, False
        while at < end and text[at] not in " \t":
            char = text[at]
            if char in "|;" or char == "&" and at > first:
                break
            if char in "\"'\u201c\u2018":
                closing = {"\u201c": "\u201d", "\u2018": "\u2019"}.get(char, char)
                close = text.find(closing, at + 1, end)
                if close < 0:
                    complete, close = False, end
                inner = text[at + 1:close]
                unknown |= char != "'" and bool(re.search(r"\$\{?\w|\$\(|<[\w -]+>", inner))
                parts.append(inner)
                at = close + 1
                continue
            placeholder = _PLACEHOLDER.match(text, at, end)
            if placeholder:
                unknown = True
                optional |= placeholder[0][0] == "[" and at == first
                parts.append(placeholder[0])
                at = placeholder.end()
                continue
            if char == "\\" and at + 1 < end and text[at + 1] in " \"'$\\|&;<>()#":
                parts.append(text[at + 1])
                at += 2
                continue
            unknown |= char in "*?" and not parts[-1:] == ["\\"]
            parts.append(char)
            at += 1
        if at == first:
            at += 1
            continue
        groups[-1].append(Word("".join(parts), first, at, unknown, optional))
    return groups, complete


def _prompted(rows: list[str], language: str) -> list[bool]:
    """Which lines begin with a prompt. A `#` is that of an administrator in a session, and otherwise it begins a comment."""
    marked = [bool(_PROMPT.match(x)) for x in rows]
    rooted = language.lower() in SESSIONS or language.lower() in ("", "text", "txt") and all(marked)
    return [m and (rooted or not _COMMENT.match(x)) for m, x in zip(marked, rows)]


def session(text: str, language: str = "") -> tuple[str, str]:
    """What a reader types, and what a sample with prompts shows as the output. Without prompts all of it is typed."""
    rows = text.split("\n")
    if language.lower() not in SHELLS or not any(marks := _prompted(rows, language)):
        return text, ""
    typed, shown, goes_on = [], [], False
    for row, mark in zip(rows, marks):
        if mark or goes_on:
            typed.append(row[_PROMPT.match(row).end():] if mark else re.sub(r"^\s*>\s", "", row))
            goes_on = typed[-1].rstrip().endswith("\\")
        else:
            shown.append(row)
    return "\n".join(typed) + "\n", "\n".join(shown)


def lines(text: str, language: str = "") -> list[Line]:
    """Commands of a code sample. A sample with prompts shows its output on the lines without one."""
    if language.lower() not in SHELLS:
        return []
    result: list[Line] = []
    rows = [(m.start(), m.end()) for m in re.finditer(r"[^\n]+", text)]
    prompted = _prompted([text[a:b] for a, b in rows], language)
    index = 0
    while index < len(rows):
        start, end = rows[index]
        shown = prompted[index]
        index += 1
        if any(prompted) and not shown:
            continue
        if shown:
            start += _PROMPT.match(text[start:end]).end()
        pieces = [(start, end)]
        while re.search(r"(?:\\|`|\^)\s*$", text[pieces[-1][0]:pieces[-1][1]]) and index < len(rows):
            a, b = pieces[-1]
            pieces[-1] = (a, a + re.search(r"(?:\\|`|\^)\s*$", text[a:b]).start())
            pieces.append((rows[index][0] + (re.match(r"\s*>\s", text[slice(*rows[index])]) or re.match("", "")).end(), rows[index][1]))
            index += 1
        groups: list[list[Word]] = [[]]
        for a, b in pieces:
            found, _ = _words(text, a, b)
            groups[-1] += found[0]
            groups += found[1:]
        for group in groups:
            variables = []
            while group and (setting := re.fullmatch(r"(?:\$env:)?([A-Za-z_]\w*)=(.*)", group[0].text)):
                variables.append((setting[1], setting[2]))
                group = group[1:]
            if group and group[0].text.lower() in ("set", "export") and len(group) == 2 and "=" in group[1].text:
                name, _, value = group[1].text.partition("=")
                result.append(Line((), ((name, value),), group[0].start, group[-1].end))
                continue
            if group or variables:
                first, last = group[0].start if group else start, group[-1].end if group else end
                shown = " ".join(squash(text[max(a, first):min(b, last)]) for a, b in pieces if a < last and b > first)
                result.append(Line(tuple(group), tuple(variables), first, last, shown))
    return result


_NAME = re.compile(r"[A-Za-z_.~/\\][\w./\\:~+-]*[\w./]|[A-Za-z]|&")
_CODE = re.compile(r"[{}]\s*$|;\s*$|\w\(|^\s*(?:from|import|def|class|return|const|let|var|if|for|while|SELECT|INSERT|UPDATE|DELETE)\b(?!.*\s-)")


def examples(text: str, language: str = "") -> list[Line]:
    """Commands that a code sample tells its reader to run. A sample without a language can hold anything, so only lines that look like a command count."""
    if language.lower() not in SHELLS:
        return []
    known = language.lower() not in ("", "text", "txt")
    result = []
    for line in lines(text, language):
        if not line.words or not _NAME.fullmatch(line.words[0].text) or line.words[0].text.endswith((":", ".")) or len(line.shown) > LONGEST:
            continue
        if known or not _CODE.search(line.shown):
            result.append(line)
    return result[:MOST]


def _plain(word: str) -> str:
    base = word.replace("\\", "/").rstrip("/").rpartition("/")[2]
    return re.sub(r"\.(?:exe|cmd|bat)$", "", base, flags=re.I)


def program_of(line: Line, known: Iterable[Program]) -> tuple[Program, int] | None:
    """Which known program the command starts and where its arguments begin."""
    words, at = line.words, 0
    names: dict[str, Program] = {}
    for item in known:
        for name in item.names:
            names.setdefault(name, item)
    while at < len(words) and _plain(words[at].text) in _WRAPPERS:
        at += 1
        while at < len(words) and (words[at].text.startswith("-") or re.fullmatch(r"\w+=.*", words[at].text)):
            at += 1
    for runner in _RUNNERS:
        if tuple(w.text for w in words[at:at + len(runner)]) == runner:
            at += len(runner)
            while at < len(words) and words[at].text.startswith("-") and words[at].text not in ("-m",):
                at += 1
            break
    if at >= len(words) or words[at].open:
        return None
    head = words[at].text
    if _PYTHON.match(_plain(head)):
        at += 1
        while at < len(words) and re.fullmatch(r"-(?:[bBdEhiIOPqsSuvVx]+|X\w*|3[.\d]*|2[.\d]*)", words[at].text):
            at += 1
        if at + 1 < len(words) and words[at].text == "-m":
            name = words[at + 1].text
            return next(((p, at + 2) for n, p in names.items() if n == name or n == name.rpartition(".")[2] or _runs(p, name)), None)
        if at < len(words) and words[at].text.endswith(".py"):
            path = words[at].text.replace("\\", "/").removeprefix("./")
            found = [p for p in names.values() if p.root.place and (p.root.place.path == path or p.root.place.path.endswith("/" + path) or path.endswith("/" + p.root.place.path))]
            return (found[0], at + 1) if len({id(p) for p in found}) == 1 else None
        return None
    if head.endswith(".py"):
        path = head.replace("\\", "/").removeprefix("./")
        found = [p for p in names.values() if p.root.place and posixpath.basename(p.root.place.path) == posixpath.basename(path)]
        return (found[0], at + 1) if len({id(p) for p in found}) == 1 else None
    found = names.get(_plain(head))
    return (found, at + 1) if found else None


def _runs(program: Program, name: str) -> bool:
    """Whether `python -m NAME` starts the program. Its package can lie in a folder such as `src`."""
    path, wanted = program.root.place.path if program.root.place else "", name.replace(".", "/")
    known = [posixpath.splitext(path)[0], *([posixpath.dirname(path)] if posixpath.basename(path) in ("__main__.py", "__init__.py", "cli.py", "main.py") else [])]
    return any(k == wanted or k.endswith("/" + wanted) for k in known)


@dataclass
class Check:
    """What the parser of the program does with one command."""

    command: Command
    problems: list[str] = field(default_factory=list)  # it refuses for certain
    open: list[str] = field(default_factory=list)  # a person or a run has to tell
    used: dict[str, str | None] = field(default_factory=dict)  # options and arguments with their values
    lacks: list[str] = field(default_factory=list)  # the problems that more words would solve
    ended: bool = False

    def lack(self, problem: str) -> None:
        self.problems.append(problem)
        self.lacks.append(problem)

    @property
    def state(self) -> str:
        return "refused" if self.problems else "open" if self.open else "accepted"


def _value_problem(option: Option, word: Word) -> str | None:
    """Why a written value cannot be one of this option."""
    text = word.text
    if word.open or _placeholder(option, text):
        return None
    if option.choices is not None and text not in {str(c) for c in option.choices}:
        numbers = all(isinstance(c, (int, Decimal)) for c in option.choices)
        if not (numbers and _same_number(text, option.choices)):
            return f"{option.name} does not accept {text}, only {', '.join(map(str, option.choices))}"
    if option.takes in ("int", "float"):
        try:
            value = int(text) if option.takes == "int" else Decimal(text)
        except (ValueError, InvalidOperation):
            return f"{option.name} expects {'a whole number' if option.takes == 'int' else 'a number'}, not {text}"
        return _bound_problem(option, value, option.low, option.high)
    return None


def _bound_problem(option: Option, value: Any, low: Any, high: Any) -> str | None:
    if isinstance(high, (int, Decimal)) and value > high:
        return f"{option.name} is at most {high}, not {value}"
    if isinstance(low, (int, Decimal)) and value < low:
        return f"{option.name} is at least {low}, not {value}"
    return None


def _same_number(text: str, choices: Iterable[Any]) -> bool:
    try:
        return Decimal(text) in {Decimal(c) for c in choices}
    except InvalidOperation:
        return False


def stands_for(text: str) -> bool:
    """`FILE`, `N` or `YYYY-MM-DD` in the place of a value."""
    return re.fullmatch(r"[A-Z][A-Z0-9_]*(?:[-|/=][A-Z][A-Z0-9_]*)*", text) is not None


def _placeholder(option: Option, text: str) -> bool:
    if stands_for(text):
        return option.choices is None or text not in {str(c).upper() for c in option.choices}
    return text.strip("<>[]").casefold() in ((option.metavar or "\0").casefold(), option.dest.casefold())


def _find(command: Command, name: str) -> tuple[Option | None, list[str]]:
    """The option behind a written name, and the candidates of an ambiguous beginning."""
    for option in command.options:
        if name in option.names or name in option.off:
            return option, []
    if command.shortens and name.startswith("--") and len(name) > 2:
        found = {id(o): (o, n) for o in command.options for n in (*o.names, *o.off) if n.startswith(name)}
        if len(found) == 1:
            return next(iter(found.values()))[0], []
        return None, sorted(n for _, n in found.values())
    return None, []


def _near(name: str, command: Command, places: Iterable[Command]) -> str:
    """A hint to the option that was probably meant."""
    other = next((c for c in places if c is not command and any(name in (*o.names, *o.off) for o in c.options)), None)
    if other is not None:
        return f", it belongs to {other.path}"
    names = [n for o in command.options for n in (*o.names, *o.off) if n.startswith("--")]
    close = difflib.get_close_matches(name, names, 1, 0.7)
    return f", similar to {close[0]}" if close else ""


def check(line: Line, program: Program, at: int) -> Check:
    """Read the words the way the parser does."""
    command = program.root
    result = Check(command)
    words = [w for w in line.words[at:]]
    words = _expanded(words)
    positionals: list[list[Word]] = [[]]  # in groups, because an option ends a list of arguments for argparse
    seen: dict[int, str] = {}
    offered: set[int] = set()  # `[--all | --only NAME]` shows what is possible and uses nothing
    plain = False
    index = 0

    def note(option: Option, name: str, value: str | None) -> None:
        if option.group is not None:
            offered.update([id(option)] if word.optional else [])
            other = next((o for o in command.options if o.group == option.group and o is not option and id(o) in seen and not {id(o), id(option)} & offered), None)
            if other is not None:
                result.problems.append(f"{name} cannot be used together with {seen[id(other)]}")
        seen[id(option)] = name
        result.used[option.name] = value
        result.ended |= option.ends

    while index < len(words) and not result.ended:  # `--help` answers and stops.
        word = words[index]
        index += 1
        text = word.text
        if word.open and not text.startswith("-"):
            if not word.optional and text not in ("...", "…"):
                positionals[-1].append(word)
            elif re.search(r"\.{3}|…|options?|flags?|args?", text, re.I):
                continue
            continue
        if text == "--" and not plain:
            plain = True
            continue
        if not plain and re.fullmatch(r"-(?:-?[^\W\d_].*|\?)", text):
            positionals += [[]] if positionals[-1] and command.dialect == "argparse" else []
            name, sep, value = text.partition("=")
            option, several = _find(command, name)
            if option is None and not name.startswith("--") and len(name) > 2:
                index = _short(command, result, note, word, words, index)
                continue
            if option is None:
                if several:
                    result.problems.append(f"{name} is ambiguous between {', '.join(several)}")
                elif any(c.open for c in command.chain):
                    result.open.append(f"{name} may exist, {command.open[0] if command.open else 'the options are not known completely'}")
                else:
                    result.problems.append(f"{command.path} has no option {name}{_near(name, command, program.commands)}")
                    # Its value would look like an argument.
                    if not sep and index < len(words) and not words[index].text.startswith("-") and not command.command(words[index].text):
                        index += 1
                continue
            if option.most == 0:
                note(option, name, None)
                if sep:
                    result.problems.append(f"{name} takes no value")
                continue
            values = [Word(value, word.start, word.end, word.open)] if sep else []
            wanted = option.most
            while not sep and len(values) < wanted and index < len(words) and (words[index].open or not re.fullmatch(r"-(?:-?[^\W\d_].*|-)", words[index].text)):
                if words[index].optional or len(values) >= option.least and option.most > 1 and command.command(words[index].text):
                    break
                values.append(words[index])
                index += 1
            note(option, name, " ".join(v.text for v in values) or None)
            if len(values) < option.least:
                result.lack(f"{name} needs a value")
            for item in values:
                _check_value(result, option, item, command)
            continue
        if command.commands and not plain:
            chosen = command.command(text)
            if chosen is None:
                if _placeholder(Option((), command.dest or "command"), text) or word.open:
                    result.open.append(f"{text} stands for a command")
                    result.command = command
                    return result
                if command.open:
                    result.open.append(f"{command.path} may have a command {text}, {command.open[0]}")
                else:
                    close = difflib.get_close_matches(text, list(command.commands), 1, 0.7)
                    result.problems.append(f"{command.path} has no command {text}" + (f", similar to {close[0]}" if close else ""))
                result.command = command
                return result
            _missing(result, command, seen, program)
            command = result.command = chosen
            continue
        positionals[-1].append(word)
    if not result.ended:
        _positionals(result, command, positionals)
        _missing(result, command, seen, program)
        if command.commands and command.needs_command:
            result.lack(f"{command.path} needs a command, such as {', '.join(list(command.commands)[:3])}")
    if any(o.when for o in command.options if o.name in result.used):
        result.open.append("an option only exists under a condition")
    known = {v for c in command.chain for o in c.options for v in _variables(o, command)}
    for name, _ in line.variables:
        prefix = name.partition("_")[0]
        if name not in known and known and any(k.partition("_")[0] == prefix for k in known):
            close = difflib.get_close_matches(name, sorted(known), 1, 0.7)
            result.open.append(f"no code of {command.path} reads {name}" + (f", similar to {close[0]}" if close else ""))
    return result


def _variables(option: Option, command: Command) -> list[str]:
    from .interface import effective
    return [n for n in effective(command, option)[0] if re.fullmatch(r"[A-Z][A-Z0-9_]+", n)]


def _expanded(words: list[Word]) -> list[Word]:
    """`[--days N]` shows an option that can be left out. It is checked like any other."""
    result: list[Word] = []
    for word in words:
        inner = word.text[1:-1] if word.optional and word.text.startswith("[") and word.text.endswith("]") else ""
        if not inner.lstrip().startswith("-"):
            result.append(word)
            continue
        for choice in inner.split("|"):
            parts = choice.split()
            result += [Word(p, word.start, word.end, bool(_PLACEHOLDER.search(p)), optional=not at) for at, p in enumerate(parts)]
    return result


def _check_value(result: Check, option: Option, word: Word, command: Command) -> None:
    problem = _value_problem(option, word)
    if problem is None and option.takes in ("int", "float") and not word.open and re.fullmatch(r"-?\d+(?:\.\d+)?", word.text):
        low, high = limits((r for c in command.chain for r in refusals(command, c)), option.dest)
        problem = _bound_problem(option, Decimal(word.text), low, high)
    if problem:
        result.problems.append(problem)


def _short(command: Command, result: Check, note: Any, word: Word, words: list[Word], index: int) -> int:
    """`-xvf name` and `-d7`."""
    letters = word.text[1:]
    for at, letter in enumerate(letters):
        option, _ = _find(command, f"-{letter}")
        if option is None:
            if any(c.open for c in command.chain):
                result.open.append(f"-{letter} may exist")
            else:
                result.problems.append(f"{command.path} has no option {word.text if at == 0 else '-' + letter}")
            return index
        if option.most == 0:
            note(option, f"-{letter}", None)
            continue
        rest = letters[at + 1:].removeprefix("=")
        value = Word(rest, word.start, word.end, word.open) if rest else words[index] if index < len(words) else None
        note(option, f"-{letter}", value.text if value else None)
        if value is None:
            result.lack(f"-{letter} needs a value")
        else:
            _check_value(result, option, value, command)
        return index if rest else index + 1
    return index


def _share(slots: list[Option], count: int) -> list[int]:
    """How many of `count` words each argument takes. As many arguments as possible take part, and the first ones are greedy."""
    least = [s.least if s.required else 0 for s in slots]
    while sum(least) > count:
        least.pop()
    result, room = [], count - sum(least)
    for slot, needed in zip(slots, least):
        more = min(room, slot.most - needed)
        room -= more
        result.append(needed + more)
    return result


def _positionals(result: Check, command: Command, groups: list[list[Word]]) -> None:
    slots = [o for o in command.options if o.positional]
    groups = [g for g in groups if g] or [[]]
    extra: list[Word] = []
    for words in groups:
        at = 0
        shares = _share(slots, len(words))
        for slot, take in zip(slots, shares):
            for word in words[at:at + take]:
                _check_value(result, slot, word, command)
            if take:
                result.used[slot.name] = " ".join(w.text for w in words[at:at + take])
            at += take
        done = len(shares)
        while done and not shares[done - 1] and words is not groups[-1]:
            done -= 1  # An argument that may be empty still waits for a later group.
        slots = slots[done:]
        extra += words[at:]
    for slot in slots:
        if slot.required and slot.least:
            result.lack(f"{command.path} needs {slot.name}")
    for word in extra:
        if any(c.open for c in command.chain):
            result.open.append(f"{word.text} may be an argument")
        elif not word.open:
            result.problems.append(f"{command.path} takes no argument {word.text}" + (" there" if result.used else ""))


def _missing(result: Check, command: Command, seen: Mapping[int, str], program: Program) -> None:
    for option in command.options:
        if option.names and option.required and not option.when and id(option) not in seen:
            result.lack(f"{command.path} needs {option.name}")
    groups = {o.group for o in command.options if o.group is not None and o.group_required}
    for group in groups:
        members = [o for o in command.options if o.group == group]
        if not any(id(o) in seen for o in members):
            result.lack(f"{command.path} needs one of {', '.join(o.name for o in members)}")
