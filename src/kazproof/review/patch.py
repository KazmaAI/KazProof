"""Changes of text files as unified diffs, which `git apply` and `patch` understand. A patch fits exactly or not at all."""
from __future__ import annotations

from collections.abc import Iterator, Mapping
from dataclasses import dataclass
import difflib
import re

from ..domain.errors import Conflict, InvalidInput
from ..domain.records import RelativePath
from ..domain.wire import Structure

NOWHERE = "/dev/null"
NO_END = "\\ No newline at end of file"
_HUNK = re.compile(r"@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")
_REFUSED = re.compile(r"(?:rename|copy) (?:from|to) |(?:old|new) mode |GIT binary patch|Binary files ")
_ESCAPES = {"n": "\n", "t": "\t", "r": "\r", "a": "\a", "b": "\b", "f": "\f", "v": "\v"}
LIMIT = 16 * 1024 * 1024


@dataclass(frozen=True)
class Hunk:
    start: int  # line of the old text, counted from 1
    old: tuple[str, ...]
    new: tuple[str, ...]


@dataclass(frozen=True)
class FilePatch:
    """`old` or `new` is missing if the file is made or deleted."""

    old: str | None
    new: str | None
    hunks: tuple[Hunk, ...]

    @property
    def path(self) -> str:
        return self.new or self.old or ""


@dataclass(frozen=True)
class _Name(Structure):
    path: RelativePath


def lines(text: str) -> list[str]:
    """Only a line feed ends a line, so that every other character survives."""
    found = text.split("\n")
    return [x + "\n" for x in found[:-1]] + ([found[-1]] if found[-1] else [])


def _quoted(name: str) -> str:
    """A name as Git writes it if it holds a mark that ends a name elsewhere."""
    if not any(c < " " or c in '"\\' for c in name):
        return name
    return '"' + "".join(c if c >= " " and c not in '"\\' else f"\\{ord(c):03o}" for c in name) + '"'


def _unquoted(name: str) -> str:
    """Git also escapes every letter outside of ASCII, unless somebody told it not to."""
    data = bytearray()
    for octal, mark, rest in re.findall(r"\\([0-7]{3})|\\(.)|([^\\]+)", name[1:-1]):
        data += bytes([int(octal, 8) & 255]) if octal else _ESCAPES.get(mark, mark).encode() if mark else rest.encode("utf-8")
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        raise InvalidInput(f"the patch names the file {name}, which is not UTF-8") from None


def make(path: str, old: str | None, new: str | None) -> str:
    """The patch of one file, or nothing if it stays the same."""
    if old == new:
        return ""
    names = [_quoted(f"{side}/{path}") for side in "ab"]
    first, second = (NOWHERE if text is None else name + ("\t" if " " in name else "") for name, text in zip(names, (old, new)))
    head = f"diff --git {names[0]} {names[1]}\n" + ("new file mode 100644\n" if old is None else "deleted file mode 100644\n" if new is None else "")
    body = difflib.unified_diff(lines(old or ""), lines(new or ""), first, second)
    return head + "".join(x if x.endswith("\n") else f"{x}\n{NO_END}\n" for x in body)


def make_all(changes: Mapping[str, tuple[str | None, str | None]]) -> str:
    return "".join(make(path, *texts) for path, texts in sorted(changes.items()))


def _side(line: str, mark: str) -> str | None:
    name = line[4:].rstrip("\r").partition("\t")[0]
    if name == NOWHERE:
        return None
    if len(name) > 1 and name[0] == name[-1] == '"':
        name = _unquoted(name)
    path = name[2:] if name.startswith(mark) else name
    return _Name(path).path


def _hunks(text: list[str], at: int) -> Iterator[tuple[int, Hunk]]:
    """Read hunks from this line on, and tell where each ends."""
    while at < len(text) and (head := _HUNK.match(text[at])):
        start, left = int(head[1]), [int(head[2] or 1), int(head[4] or 1)]
        old, new, first = [], [], at + 1
        at += 1
        while any(left) or at < len(text) and text[at].startswith("\\"):
            if at >= len(text):
                raise InvalidInput(f"the patch ends inside of the change at its line {first}")
            mark, rest = text[at][:1] or " ", text[at][1:] + "\n"
            if mark == "\\":
                side = [s for s, m in ((old, "-"), (new, "+")) if text[at - 1][:1] in (m, " ", "")]
                for items in side:
                    items[-1] = items[-1][:-1]
            elif mark in " -+":
                for items, index, other in ((old, 0, "+"), (new, 1, "-")):
                    if mark != other:
                        items.append(rest)
                        left[index] -= 1
            if mark not in " -+\\" or min(left) < 0:
                raise InvalidInput(f"line {at + 1} of the patch does not belong to the change at its line {first}")
            at += 1
        yield at, Hunk(start, tuple(old), tuple(new))


def parse(text: str) -> tuple[FilePatch, ...]:
    """Read a patch. Words around it, such as those of an e-mail, are ignored."""
    if len(text) > LIMIT:
        raise InvalidInput("the patch is too large")
    rows, at, found = text.split("\n"), 0, []
    while at < len(rows):
        if _REFUSED.match(rows[at]):
            raise InvalidInput(f"line {at + 1} of the patch says “{rows[at][:60].strip()}”. Only changes of text in files that keep their name can be read")
        if _HUNK.match(rows[at]):
            raise InvalidInput(f"line {at + 1} of the patch changes a file that it does not name")
        if not (rows[at].startswith("--- ") and at + 1 < len(rows) and rows[at + 1].startswith("+++ ")):
            at += 1
            continue
        old, new = _side(rows[at], "a/"), _side(rows[at + 1], "b/")
        if old is None and new is None or None not in (old, new) and old != new:
            raise InvalidInput(f"line {at + 1} of the patch names two different files")
        at, hunks = at + 2, []
        for at, hunk in _hunks(rows, at):
            hunks.append(hunk)
        if not hunks:
            raise InvalidInput(f"the patch names {new or old} without a change")
        found.append(FilePatch(old, new, tuple(hunks)))
    if not found:
        raise InvalidInput("the file holds no patch")
    if len({x.path for x in found}) != len(found):
        raise InvalidInput("the patch names a file twice")
    return tuple(found)


def apply(item: FilePatch, text: str | None) -> str | None:
    """The changed text. Every line that the patch names has to be where it says."""
    if (item.old is None) != (text is None):
        raise Conflict(f"{item.path} {'exists already' if text is not None else 'does not exist'}")
    rows, result, at = lines(text or ""), [], 0
    for hunk in item.hunks:
        first = hunk.start - 1 if hunk.old else hunk.start
        if first < at or tuple(rows[first:first + len(hunk.old)]) != hunk.old:
            same = [x.rstrip("\r\n") for x in rows[max(first, 0):max(first, 0) + len(hunk.old)]] == [x.rstrip("\r\n") for x in hunk.old]
            raise Conflict(f"the patch does not fit {item.path} at line {hunk.start}" + (", its lines end differently" if same and first >= at else ""))
        result += [*rows[at:first], *hunk.new]
        at = first + len(hunk.old)
    changed = "".join([*result, *rows[at:]])
    if item.new is None:
        if changed:
            raise Conflict(f"the patch deletes {item.path} but leaves a part of it")
        return None
    return changed
