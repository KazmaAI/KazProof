"""Change single values of a TOML text. Whatever nobody named stays as it is, with its notes, its order and its line breaks."""
from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
import copy
import json
import re
import tomllib
from typing import Any

from ..domain.errors import Conflict, InvalidInput
from .structured import Entry, has_notes, parse_key, toml_entries

Path = tuple[Any, ...]
BY_HAND = "Change it in the text of the file"


def edited(text: str, edits: Sequence[Mapping[str, Any]]) -> str:
    """The text with these changes. Each has a key in `at`, such as `terms[2].names`, and one of `to` (the new value), `add` (a new row of a list) and `remove`.

    All keys mean the text as it is now. The result is read again, and if it does not say exactly what was asked for, nothing is returned.
    """
    steps = sorted(map(_step, edits), key=lambda x: x[0])
    removed = sorted((s for s in steps if s[0] == 1), key=lambda s: [(isinstance(x, int), x) for x in s[1]], reverse=True)  # From the end, so that the other rows keep their number.
    wanted = tomllib.loads(text)
    try:
        for kind, path, value in [*(s for s in steps if s[0] == 0), *removed, *(s for s in steps if s[0] == 2)]:
            _apply(wanted, kind, path, value)
            text = _remove(text, path) if kind == 1 else _put(text, path, value) if kind == 0 else _add(text, path, value)
            if kind == 1 and isinstance(path[-1], int) and not _reach(wanted, path[:-1]) and _reach(tomllib.loads(text), path[:-1]) is None:
                del _reach(wanted, path[:-2])[path[-2]]  # A list of tables is gone with its last row.
        same = tomllib.loads(text) == wanted
    except tomllib.TOMLDecodeError:
        same = False
    if not same:
        raise Conflict(f"this part of the file is written in a way that a form cannot change. {BY_HAND}")
    return text


def _step(edit: Any) -> tuple[int, Path, Any]:
    if not isinstance(edit, Mapping) or not isinstance(edit.get("at"), str) or len(edit) != 2 or not (kind := edit.keys() & {"to", "add", "remove"}):
        raise InvalidInput('a change is an object with "at" and one of "to", "add" and "remove"')
    path = tuple(parse_key(edit["at"]))
    if any(isinstance(x, tuple) for x in path) or isinstance(path[0], int):
        raise InvalidInput(f"{edit['at']} names no place, count the rows of a list from 0")
    name, = kind
    if name == "remove" and edit["remove"] is not True:
        raise InvalidInput('"remove" expects true')
    return ("to", "remove", "add").index(name), path, edit[name]


def _apply(data: Any, kind: int, path: Path, value: Any) -> None:
    """The same change to the values, as the measure for the text."""
    at = data
    try:
        for step in path[:-1]:
            at = at.setdefault(step, {}) if isinstance(at, dict) and kind == 0 else at[step]
        if kind == 2:
            (at.setdefault(path[-1], []) if isinstance(at, dict) else at[path[-1]]).append(copy.deepcopy(value))
        elif kind == 1:
            del at[path[-1]]
        elif isinstance(at, list) and not 0 <= path[-1] < len(at):
            raise IndexError
        else:
            at[path[-1]] = copy.deepcopy(value)
    except (KeyError, IndexError, TypeError, AttributeError):
        raise InvalidInput(f"the file has no {_told(path)}") from None


def _told(path: Path) -> str:
    return "".join(f"[{x}]" if isinstance(x, int) else f".{x}" for x in path).lstrip(".")


# Writing -----------------------------------------------------------------------------------

def written(value: Any) -> str:
    """A value in one line. JSON and TOML share the form of a text, except for one sign."""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int):
        return str(value)
    if isinstance(value, str):
        if any("\ud800" <= c <= "\udfff" for c in value):
            raise InvalidInput("a text holds half of a sign")
        return json.dumps(value, ensure_ascii=False).replace("\x7f", "\\u007f")
    if isinstance(value, (list, tuple)):
        return f"[{', '.join(map(written, value))}]"
    if isinstance(value, Mapping) and all(isinstance(k, str) for k in value):
        return "{ " + ", ".join(f"{_key(k)} = {written(v)}" for k, v in value.items()) + " }" if value else "{}"
    raise InvalidInput("a value is a text, a whole number, true, false, a list or a table")


def _key(name: str) -> str:
    return name if re.fullmatch(r"[A-Za-z0-9_-]+", name) else written(name)


def _rows(value: Mapping[str, Any], end: str, indent: str = "") -> str:
    return "".join(f"{indent}{_key(k)} = {written(v)}{end}" for k, v in value.items())


# Places ------------------------------------------------------------------------------------

def _entries(text: str) -> list[Entry]:
    return list(toml_entries(text.replace("\r\n", " \n")))  # Equal length, so the places fit the text.


def _after(text: str, at: int) -> int:
    """Where the next line begins."""
    found = text.find("\n", at)
    return len(text) if found < 0 else found + 1


def _ending(text: str, at: int) -> str:
    """The line break that is used there, or else in the file."""
    line = text[text.rfind("\n", 0, at) + 1:_after(text, at)]
    return "\r\n" if line.endswith("\r\n") or not line.endswith("\n") and "\r\n" in text else "\n"


def _insert(text: str, at: int, lines: str) -> str:
    """Whole lines at the beginning of a line. The last line of a file can lack its end."""
    return text[:at] + (_ending(text, max(0, at - 1)) if at and text[at - 1] != "\n" else "") + lines + text[at:]


def _holds(entry: Entry, path: Path) -> bool:
    return entry.path[:len(path)] == path


def _sections(entries: Sequence[Entry]) -> Iterable[tuple[Entry, list[Entry]]]:
    """Each table that has a line of its own, with the entries below that line."""
    found: list[tuple[Entry, list[Entry]]] = []
    for entry in entries:
        if entry.table:
            found.append((entry, []))
        elif found:
            found[-1][1].append(entry)
    return found


# Changes -----------------------------------------------------------------------------------

def _reach(at: Any, path: Path) -> Any:
    """What stands at this place, or nothing."""
    for step in path:
        if not (isinstance(at, dict) and step in at or isinstance(at, list) and isinstance(step, int) and step < len(at)):
            return None
        at = at[step]
    return at


def _get(text: str, path: Path) -> Any:
    return _reach(tomllib.loads(text), path)


def _outer(entries: Sequence[Entry], path: Path) -> Path | None:
    """The key whose value holds this place in itself, such as a table in braces."""
    return next((e.path for e in entries if not e.table and len(e.path) < len(path) and e.path == path[:len(e.path)]), None)


def _put(text: str, path: Path, value: Any) -> str:
    entries = _entries(text)
    if own := next((e for e in entries if e.path == path and not e.table), None):
        former = text[own.value:own.end]
        if has_notes(former):
            raise Conflict(f"{_told(path)} holds notes, and a form would lose them. {BY_HAND}")
        new = written(value)
        if isinstance(value, (list, tuple)) and value and "\n" in former:  # It had a line for each member and keeps that form.
            end = _ending(text, own.value)
            first = former.splitlines()[1]
            indent = first[:len(first) - len(first.lstrip())] or "  "
            new = "[" + end + "".join(f"{indent}{written(x)},{end}" for x in value) + "]"
        return text[:own.value] + new + text[own.end:]
    if outer := _outer(entries, path):
        return _whole(text, outer, 0, path, value)
    if any(_holds(e, path) for e in entries):  # A table with lines of its own. Only what differs is touched.
        if not isinstance(value, Mapping):
            raise Conflict(f"{_told(path)} is a table with lines of its own. {BY_HAND}")
        for name in [k for k in _get(text, path) if k not in value]:
            text = _remove(text, (*path, name))
        for name, inner in value.items():
            if _get(text, (*path, name)) != inner:
                text = _put(text, (*path, name), inner)
        return text
    return _new(text, entries, path, value)


def _whole(text: str, outer: Path, kind: int, path: Path, value: Any) -> str:
    """Write a value again that holds the place in itself."""
    now = _get(text, outer)
    _apply(now, kind, path[len(outer):], value)
    return _put(text, outer, now)


def _new(text: str, entries: Sequence[Entry], path: Path, value: Any) -> str:
    """A key that is not there yet goes behind the last one of its table."""
    parent, name = path[:-1], path[-1]
    if isinstance(name, int):
        raise Conflict(f"{_told(path)} is no place in this file")
    if not parent:
        if isinstance(value, Mapping):
            return _block(text, len(text), f"[{_key(name)}]", value)
        first = next((e.start for e in entries if e.table), len(text) + 1)
        beside = [e for e in entries if e.end < first]
        head = None
    else:
        head, beside = next(((t, rows) for t, rows in _sections(entries) if t.path == parent), (None, []))
        if head is None:
            if not any(_holds(e, parent) for e in entries):
                return _new(text, entries, parent, {name: value})
            if dotted := next((e for e in reversed(entries) if not e.table and _holds(e, parent) and len(e.path) - e.names < len(parent)), None):  # names.en = […] gets a neighbor of its own form.
                names = (*dotted.path[len(dotted.path) - dotted.names:len(parent)], name)
                begin = text.rfind("\n", 0, dotted.start) + 1
                return _insert(text, _after(text, dotted.end), f"{text[begin:dotted.start]}{'.'.join(map(_key, names))} = {written(value)}{_ending(text, dotted.end)}")
            if any(isinstance(x, int) for x in parent):
                raise Conflict(f"{_told(parent)} is written in a way that a form cannot change. {BY_HAND}")
            return _block(text, len(text), f"[{'.'.join(map(_key, parent))}]", {name: value})
    last = beside[-1] if beside else head
    if last is None:
        return _insert(text, 0, _rows({name: value}, _ending(text, 0)))
    begin = text.rfind("\n", 0, last.start) + 1
    return _insert(text, _after(text, last.end), _rows({name: value}, _ending(text, last.end), text[begin:last.start]))


def _block(text: str, at: int, head: str, value: Mapping[str, Any]) -> str:
    """A table with a line of its own, apart from its neighbors."""
    end = _ending(text, max(0, at - 1))
    before = "" if not text[:at].strip() or re.search(r"\n[ \t\r]*\n\Z", text[:at]) else end
    after = "" if not text[at:].strip() or re.match(r"[ \t]*\r?\n", text[at:]) else end
    return _insert(text, at, before + head + end + _rows(value, end) + after)


def _add(text: str, path: Path, value: Any) -> str:
    """One more row at the end of a list."""
    entries = _entries(text)
    if any(e.path == path and not e.table for e in entries):
        return _put(text, path, [*_get(text, path), value])
    if outer := _outer(entries, path):
        return _whole(text, outer, 2, path, value)
    if not isinstance(value, Mapping) or any(isinstance(x, int) for x in path):
        raise Conflict(f"{_told(path)} cannot get another row in a form. {BY_HAND}")
    rows = [e for e in entries if _holds(e, path)]
    return _block(text, _after(text, rows[-1].end) if rows else len(text), f"[[{'.'.join(map(_key, path))}]]", value)


def _remove(text: str, path: Path) -> str:
    entries = _entries(text)
    if own := next((e for e in entries if e.path == path and not e.table), None):
        begin = text.rfind("\n", 0, own.start) + 1
        return text[:begin] + text[_after(text, own.end):]
    if outer := _outer(entries, path):
        return _whole(text, outer, 1, path, None)
    gone = []
    for head, rows in _sections(entries):
        if _holds(head, path):
            end = _after(text, (rows[-1] if rows else head).end)
            apart = re.search(r"(?:\A|\n)[ \t]*\r?\n[ \t]*\Z", text[:head.start])
            blank = re.match(r"(?:[ \t]*\r?\n)+", text[end:]) if apart else None  # One of two empty lines is enough.
            gone.append((head.start, end + (blank.end() if blank else 0)))
    gone += [(e.start, _after(text, e.end)) for e in entries if not e.table and _holds(e, path) and not any(a <= e.start < b for a, b in gone)]  # names with a dot
    for start, end in sorted(gone, reverse=True):
        text = text[:text.rfind("\n", 0, start) + 1] + text[end:]
    return text
