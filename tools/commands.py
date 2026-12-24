"""Write docs/COMMANDS.md, the list of every command and option, from the program itself.

    python tools/commands.py          write the page
    python tools/commands.py --check  exit with 1 if the page is not current
"""
from __future__ import annotations

import argparse
from collections.abc import Iterator
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src")]

from kazproof.interfaces.cli import parser  # noqa: E402

PAGE = ROOT / "docs/COMMANDS.md"
HEAD = """# Every command

This page lists the commands of KazProof with all of their options. It is written from the program, so it belongs to exactly this version. `kazproof COMMAND --help` shows the same in the terminal. What the commands are for stands in the [guides](README.md).

In the first line of each command, `[…]` is optional and `…` can be repeated. `CONFIG` is the project file, usually `project.toml`. If the last column of a table is empty, the meaning says what happens without the option. Three options mean the same everywhere and are not explained again:

| Option | Meaning |
| --- | --- |
| `--json` | Return the full result as JSON |
| `--state-dir PATH` | Keep or look for the state in this folder instead of the one of the project. The path is absolute |
| `--help` | Show the command with its options |
"""
COMMON = ("--json", "--state-dir", "--help")


def main() -> int:
    options = argparse.ArgumentParser(description="Write docs/COMMANDS.md from the program.")
    options.add_argument("--check", action="store_true", help="only say whether the page is current")
    wanted = page()
    if options.parse_args().check:
        current = PAGE.is_file() and PAGE.read_text(encoding="utf-8") == wanted
        print(f"{PAGE.relative_to(ROOT).as_posix()} is {'current' if current else 'not current, run python tools/commands.py'}")
        return int(not current)
    PAGE.write_text(wanted, encoding="utf-8", newline="\n")
    print(f"wrote {PAGE.relative_to(ROOT).as_posix()}")
    return 0


def page() -> str:
    found = list(commands(parser()))
    return HEAD + "\n".join(["", "## Contents", "", *_contents([name for name, _, _ in found])]) + "\n" + "".join(_section(name, text, command) for name, text, command in found)


def commands(command: argparse.ArgumentParser, name: str = "kazproof", text: str = "") -> Iterator[tuple[str, str, argparse.ArgumentParser]]:
    """Every command that does something, with what its list of commands says about it."""
    groups = [a for a in command._actions if isinstance(a, argparse._SubParsersAction)]
    if not groups:
        yield name, text, command
    for group in groups:
        told = {a.dest: a.help or "" for a in group._choices_actions}
        for word, inner in group.choices.items():
            yield from commands(inner, f"{name} {word}", told.get(word, ""))


def _contents(names: list[str]) -> Iterator[str]:
    """One line for each group of commands, and one for those that stand alone."""
    groups: dict[str, list[str]] = {}
    for name in names:
        _, first, *rest = name.split()
        groups.setdefault(first if rest else "", []).append(f"[{' '.join(rest) or first}](#{name.replace(' ', '-')})")
    for group, links in groups.items():
        yield f"- {f'`{group}`' if group else 'Single commands'}: {', '.join(links)}"


def takes(action: argparse.Action) -> str:
    if action.nargs == 0:
        return ""
    if isinstance(action.metavar, str):
        return action.metavar if action.option_strings else action.metavar.upper()
    return "VALUE" if action.choices else action.dest.upper()


def _usage(name: str, command: argparse.ArgumentParser) -> str:
    """Written here, because each version of Python writes it a little differently."""
    either = {id(a): group for group in command._mutually_exclusive_groups for a in group._group_actions}
    words, done = [name], set()
    order = sorted((a for a in command._actions if "--help" not in a.option_strings), key=lambda a: (bool(a.option_strings), not a.required and bool(a.option_strings)))
    for action in order:
        group = either.get(id(action))
        if group is None:
            words.append(_word(action, action.required))
        elif id(group) not in done:
            done.add(id(group))
            inner = " | ".join(_word(a, True) for a in group._group_actions)
            words.append(f"({inner})" if group.required else f"[{inner}]")
    return " ".join(words)


def _word(action: argparse.Action, required: bool) -> str:
    value = takes(action)
    if not action.option_strings:
        word = value + ("…" if action.nargs in ("*", "+") else "")
        return word if action.nargs not in ("*", "?") else f"[{word}]"
    word = " ".join(w for w in (action.option_strings[0], value) if w) + ("…" if isinstance(action, argparse._AppendAction) or action.nargs in ("*", "+") else "")
    return word if required else f"[{word}]"


def _section(name: str, text: str, command: argparse.ArgumentParser) -> str:
    lines = ["", f"## {name}", "", _sentence(text), "", "```sh", _usage(name, command), "```"]
    rows = [a for a in command._actions if not {*COMMON} & {*a.option_strings}]
    if rows:
        lines += ["", "| Argument or option | Meaning | Default |", "| --- | --- | --- |", *(_row(a) for a in rows)]
    return "\n".join(lines) + "\n"


def _row(action: argparse.Action) -> str:
    names = ", ".join(f"`{n}`" for n in action.option_strings) or f"`{takes(action)}`"
    allowed = f". Allowed: {', '.join(f'`{c}`' for c in action.choices)}" if action.choices else ""
    return f"| {names} | {_cell(_sentence(action.help or '') + allowed)} | {_default(action)} |"


def _default(action: argparse.Action) -> str:
    if action.required and action.nargs not in ("*", "?"):  # Python 3.11 calls an argument required that can be left out
        return "required"
    if action.nargs == 0:
        return "off"
    if action.default in (None, "", [], (), argparse.SUPPRESS):
        return "" if "efault" in (action.help or "") else "none"
    return f"`{action.default}`"


def _sentence(text: str) -> str:
    return text[:1].upper() + text[1:]


def _cell(text: str) -> str:
    return re.sub(r"(?<![\w`-])--[a-z][\w-]*", r"`\g<0>`", text.replace("%%", "%").replace("|", "\\|"))


if __name__ == "__main__":
    raise SystemExit(main())
