"""Write docs/COMMANDS.md and docs/COMMANDS.ar.md, the list of every command and option, from the program itself.

    python tools/commands.py          write both pages
    python tools/commands.py --check  exit with 1 if a page is not current

The program speaks English. `commands.ar.json` beside this file has the Arabic for each of its sentences.
"""
from __future__ import annotations

import argparse
from collections.abc import Iterator
from dataclasses import dataclass, field
import json
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src")]

from kazproof.interfaces.cli import parser  # noqa: E402

SENTENCES = ROOT / "tools/commands.ar.json"
COMMON = ("--json", "--state-dir", "--help")


@dataclass(frozen=True)
class Edition:
    """The page in one language: its own words, and those for the sentences of the program."""
    name: str
    head: str
    contents: str
    single: str
    comma: str
    columns: str
    allowed: str
    required: str
    off: str
    none: str
    sentences: dict[str, str] = field(default_factory=dict)

    @property
    def page(self) -> Path:
        return ROOT / "docs" / self.name


ENGLISH = Edition("COMMANDS.md", """# Every command

[هذا الدليل بالعربية](COMMANDS.ar.md)

This page lists the commands of KazProof with all of their options. It is written from the program, so it belongs to exactly this version. `kazproof COMMAND --help` shows the same in the terminal. What the commands are for stands in the [guides](README.md).

In the first line of each command, `[…]` is optional and `…` can be repeated. `CONFIG` is the project file, usually `project.toml`. If the last column of a table is empty, the meaning says what happens without the option. Three options mean the same everywhere and are not explained again:

| Option | Meaning |
| --- | --- |
| `--json` | Return the full result as JSON |
| `--state-dir PATH` | Keep or look for the state in this folder instead of the one of the project. The path is absolute |
| `--help` | Show the command with its options |
""", "Contents", "Single commands", ", ", "Argument or option | Meaning | Default", "Allowed", "required", "off", "none")
ARABIC = Edition("COMMANDS.ar.md", """# كل الأوامر

[This guide in English](COMMANDS.md)

تذكر هذه الصفحة أوامر KazProof مع كل خياراتها. وهي مكتوبة من البرنامج نفسه، ولذلك تخص هذا الإصدار تمامًا. ويعرض `kazproof COMMAND --help` الشيء نفسه في الطرفية، بالإنجليزية. أما الغرض من الأوامر فتشرحه [الأدلة](README.ar.md).

في السطر الأول من كل أمر يكون ما بين `[…]` اختياريًا، ويمكن تكرار ما بعده `…`. و`CONFIG` هو ملف المشروع، واسمه عادةً `project.toml`. وإذا كان آخر عمود في الجدول فارغًا، يقول المعنى ما الذي يحدث بدون الخيار. وهناك ثلاثة خيارات لها المعنى نفسه في كل مكان، ولا تُشرح مرة أخرى:

| الخيار | معناه |
| --- | --- |
| `--json` | اعرض النتيجة الكاملة بصيغة JSON |
| `--state-dir PATH` | احفظ البيانات في هذا المجلد أو ابحث عنها فيه، بدلًا من مجلد المشروع. ويُكتب المسار كاملًا |
| `--help` | اعرض الأمر مع خياراته، بالإنجليزية |
""", "المحتويات", "أوامر مفردة", "، ", "القيمة أو الخيار | المعنى | الافتراضي", "القيم المسموح بها", "إلزامي", "متوقف", "لا شيء",
                 json.loads(SENTENCES.read_text(encoding="utf-8")))


def main() -> int:
    options = argparse.ArgumentParser(description="Write docs/COMMANDS.md and docs/COMMANDS.ar.md from the program.")
    options.add_argument("--check", action="store_true", help="only say whether the pages are current")
    check, code = options.parse_args().check, 0
    if lacking := [x for x in sentences() if x not in ARABIC.sentences]:
        print(*(f"no Arabic in {SENTENCES.name}: {x}" for x in lacking), sep="\n")
        return 1
    for edition in (ENGLISH, ARABIC):
        wanted, shown = page(edition), edition.page.relative_to(ROOT).as_posix()
        if check:
            current = edition.page.is_file() and edition.page.read_text(encoding="utf-8") == wanted
            print(f"{shown} is {'current' if current else 'not current, run python tools/commands.py'}")
            code |= not current
        else:
            edition.page.write_text(wanted, encoding="utf-8", newline="\n")
            print(f"wrote {shown}")
    return code


def page(edition: Edition = ENGLISH) -> str:
    found = list(commands(parser()))
    contents = _contents([name for name, _, _ in found], edition)
    return edition.head + "\n".join(["", f"## {edition.contents}", "", *contents]) + "\n" + "".join(_section(name, text, command, edition) for name, text, command in found)


def sentences() -> list[str]:
    """Everything that the page takes from the program and that has to be said in Arabic too, in its order."""
    told = ((text, *(a.help or "" for a in _rows(command))) for _, text, command in commands(parser()))
    return list(dict.fromkeys(_sentence(text) for texts in told for text in texts))


def commands(command: argparse.ArgumentParser, name: str = "kazproof", text: str = "") -> Iterator[tuple[str, str, argparse.ArgumentParser]]:
    """Every command that does something, with what its list of commands says about it."""
    groups = [a for a in command._actions if isinstance(a, argparse._SubParsersAction)]
    if not groups:
        yield name, text, command
    for group in groups:
        told = {a.dest: a.help or "" for a in group._choices_actions}
        for word, inner in group.choices.items():
            yield from commands(inner, f"{name} {word}", told.get(word, ""))


def _contents(names: list[str], edition: Edition) -> Iterator[str]:
    """One line for each group of commands, and one for those that stand alone."""
    groups: dict[str, list[str]] = {}
    for name in names:
        _, first, *rest = name.split()
        groups.setdefault(first if rest else "", []).append(f"[{' '.join(rest) or first}](#{name.replace(' ', '-')})")
    for group, links in groups.items():
        yield f"- {f'`{group}`' if group else edition.single}: {edition.comma.join(links)}"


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


def _rows(command: argparse.ArgumentParser) -> list[argparse.Action]:
    return [a for a in command._actions if not {*COMMON} & {*a.option_strings}]


def _section(name: str, text: str, command: argparse.ArgumentParser, edition: Edition) -> str:
    lines = ["", f"## {name}", "", _said(text, edition), "", "```sh", _usage(name, command), "```"]
    if rows := _rows(command):
        lines += ["", f"| {edition.columns} |", "| --- | --- | --- |", *(_row(a, edition) for a in rows)]
    return "\n".join(lines) + "\n"


def _row(action: argparse.Action, edition: Edition) -> str:
    names = edition.comma.join(f"`{n}`" for n in action.option_strings) or f"`{takes(action)}`"
    allowed = f". {edition.allowed}: {edition.comma.join(f'`{c}`' for c in action.choices)}" if action.choices else ""
    return f"| {names} | {_cell(_said(action.help or '', edition) + allowed)} | {_default(action, edition)} |"


def _default(action: argparse.Action, edition: Edition = ENGLISH) -> str:
    if action.required and action.nargs not in ("*", "?"):  # Python 3.11 calls an argument required that can be left out
        return edition.required
    if action.nargs == 0:
        return edition.off
    if action.default in (None, "", [], (), argparse.SUPPRESS):
        return "" if "efault" in (action.help or "") else edition.none
    return f"`{action.default}`"


def _said(text: str, edition: Edition) -> str:
    return edition.sentences.get(_sentence(text), _sentence(text))


def _sentence(text: str) -> str:
    return text[:1].upper() + text[1:]


def _cell(text: str) -> str:
    """Options in code, also where the program only writes them, and no sign that would end the cell."""
    return re.sub(r"`[^`]*`|(?<![\w-])--[a-z][\w-]*", lambda m: m[0] if m[0][0] == "`" else f"`{m[0]}`", text.replace("%%", "%").replace("|", "\\|"))


if __name__ == "__main__":
    raise SystemExit(main())
