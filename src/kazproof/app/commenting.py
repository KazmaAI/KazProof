"""Decide what becomes of the note about a change where people discuss it. Nothing is sent. The operator's own script does what the answer says, or does not."""
from __future__ import annotations

from collections.abc import Iterator
import json
from pathlib import Path
import re
from typing import Any

from ..domain.errors import InvalidInput
from ..report.change import QUIET
from ..storage.folder import read_all
from .changing import FILES, PARTS, RESULT
from .outcome import Outcome

LIMIT = 50_000_000
WHY = {
    "not_allowed": "The project file of the base does not allow comments. It would need comment = true in [change].",
    "limited_source": "The note may quote sources that not everybody may read: {names}. Make it with --for and a permission file.",
    "stale_head": "The change went on. The result is about {checked}, and the newest commit is {head}.",
    "nothing_new": "Nothing new was found, and there is no earlier note to correct.",
    "unchanged": "The note is there already.",
    "first": "There is no note yet.",
    "changed": "The note that is there says something else.",
}


def _author(row: dict[str, Any]) -> str:
    """Services call it the user or the author, with a login or a username."""
    who = row.get("user", row.get("author"))
    if isinstance(who, dict):
        who = who.get("login", who.get("username"))
    return who if isinstance(who, str) else ""


def _rows(data: Any) -> Iterator[dict[str, Any]]:
    """One list, or a list of pages."""
    if not isinstance(data, list):
        raise InvalidInput("the file of comments holds no list")
    for item in data:
        if isinstance(item, list):
            yield from _rows(item)
        elif isinstance(item, dict) and type(item.get("id")) in (int, str) and isinstance(item.get("body"), str | None):
            yield item
        else:
            raise InvalidInput("a comment in the file has no id or its body is no text")


def _read(path: Path) -> list[dict[str, Any]]:
    try:
        with path.open("rb") as stream:
            raw = stream.read(LIMIT + 1)
        if len(raw) > LIMIT:
            raise InvalidInput(f"the file of comments exceeds {LIMIT} bytes")
        return list(_rows(json.loads(raw.decode("utf-8-sig"))))
    except (ValueError, RecursionError) as error:
        raise error if isinstance(error, InvalidInput) else InvalidInput("the file of comments is no valid JSON") from None


def _same(one: str, other: str) -> bool:
    """Services change line ends and the space around a text."""
    return one.replace("\r\n", "\n").strip() == other.replace("\r\n", "\n").strip()


def comment(folder: Path, *, comments: Path, author: str, head: str, language: str | None = None) -> Outcome:
    """`author` is the account that writes the notes. Anybody can copy the line that marks one, so only notes of this account count."""
    if not author.strip():
        raise InvalidInput("name the account that writes the notes with --author")
    if not re.fullmatch(r"[0-9a-f]{40}|[0-9a-f]{64}", head):
        raise InvalidInput("--head expects the whole ID of the newest commit of the change")
    about, files = read_all(folder, FILES)
    whole = json.loads(files[RESULT])
    result = whole["result"]
    notes = sorted(x for x in files if x.startswith("comment."))
    name = f"comment.{language}.md" if language else "comment.en.md" if "comment.en.md" in notes else notes[0]
    if name not in files:
        raise InvalidInput(f"the result has no {name}, it has {', '.join(notes)}")
    checked, text, mark = result["head"]["commit"], files[name].decode("utf-8"), about["note"]
    if checked is None:
        raise InvalidInput("this result is about staged files, which nobody else can see")
    own = [x for x in _read(comments) if _author(x).casefold() == author.casefold() and (x["body"] or "").lstrip().startswith(mark)]
    said = any(result[k] for k in PARTS if k != "questions") or any(x["kind"] not in QUIET for x in result["questions"]) or whole["completeness"] != "complete"
    action, why, target = "none", "", own[0]["id"] if own else None
    if not result["comment"]["allowed"]:
        why = "not_allowed"
    elif result["comment"]["limited"]:
        why = "limited_source"
    elif checked != head:
        why = "stale_head"
    elif not own:
        action, why = ("create", "first") if said else ("none", "nothing_new")
    else:
        action, why = ("none", "unchanged") if _same(own[0]["body"], text) else ("update", "changed")
    told = WHY[why].format(names=", ".join(result["comment"]["limited"]), checked=(checked or "")[:12], head=head[:12])
    row = {"action": action, "reason": why, "comment": target, "file": name if action != "none" else None, "repeated": [x["id"] for x in own[1:]], "change": result["id"], "head": checked}
    lines = [f"{action}{f' {target}' if action == 'update' else ''}  {told}", *([f"The same account has more notes about this project here: {', '.join(str(x) for x in row['repeated'])}"] if row["repeated"] else [])]
    return Outcome("change comment", row, lines)
