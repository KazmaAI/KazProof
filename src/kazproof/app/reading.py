"""Show what a reader took out of one captured file, where each part stands, and what it could not read."""
from __future__ import annotations

from pathlib import Path
from typing import Any

from ..domain import records as r
from ..domain.errors import InvalidInput
from ..extract.text import squash
from ..extract.transcript import CERTAIN
from ..project import load_project
from .capture import current_view, pick
from .outcome import Outcome, count
from .workspace import open_store

SHOWN = 200  # parts, unless somebody wants more


def read(config: Path, source: str, path: str, *, limit: int = SHOWN, skip: int = 0, state_dir: Path | None = None) -> Outcome:
    project = load_project(config, state_dir=state_dir)
    chosen = pick(project, [source])[0]
    if limit < 1 or skip < 0:
        raise InvalidInput("--limit expected a number from 1, and --skip one from 0")
    with open_store(project) as store:
        view = current_view(store, r.named_id("source", chosen.id))
        if view is None:
            raise InvalidInput(f"{chosen.id} was not captured yet, run kazproof snapshot")
        if path not in view.entries:
            raise InvalidInput(f"{chosen.id} has no file {path} in its last capture" + (f", because {why}" if (why := view.hidden(path)) else ""))
        if why := view.unread(path):
            return Outcome("read", {"source": chosen.id, "path": path, "parts": [], "problems": [{"at": "the file", "reason": "unreadable", "detail": why}]}, [f"{chosen.id}/{path}", f"  not read: {why}"], completeness="partial")
        entry, document, transcript = view.entries[path], view.document(path), view.transcript(path)
        parts = [_part(document, transcript, b) for b in document.blocks if b.status == "parsed" and b.form not in ("link", "metadata")]
        problems = [{"at": str(p.attrs.get("place") or document.where(p.start, p.end)), "reason": p.status, "detail": p.detail} for p in document.problems]
    unsure = [p for p in parts if p.get("confidence") is not None and p["confidence"] < CERTAIN]
    result: dict[str, Any] = {"source": chosen.id, "path": path, "media_type": entry.media_type, "content": entry.blob, "reader": transcript.reader if transcript else document.form, "parts": parts, "problems": problems, "left_out": dict(document.left_out)}
    lines = [f"{chosen.id}/{path}", f"  {count(len(parts), 'part')}, read as {result['reader']}"]
    if transcript is not None:
        result |= {"version": transcript.version, "pages": transcript.pages, "pictures": transcript.pictures, "recognizer": transcript.recognizer}
        lines[1] += (f", {count(transcript.pages, transcript.unit or 'page')}" if transcript.pages else "") + (f", text in pictures by {transcript.recognizer}" if transcript.recognizer else "")
    lines += [f"  not read: {p['at']}: {p['detail']}" for p in problems[:20]]
    lines += [f"  {len(problems) - 20} more parts were not read, see --json"] if len(problems) > 20 else []
    lines += [f"  left out: {number} {kind}" for kind, number in document.left_out.items()]
    if unsure:
        lines.append(f"  {count(len(unsure), 'part')} with characters that are not certain, marked with ?")
    for part in parts[skip:skip + limit]:
        doubt = f"  ?{part['confidence']}%" if part in unsure else ""
        lines.append(f"  {part['at']}  {part['form']}{doubt}  {part['text'][:160]}")
    if left := max(0, len(parts) - skip - limit):
        lines.append(f"  {left} more, see --skip, --limit and --json")
    return Outcome("read", result, lines, completeness="partial" if problems else "complete", suppressed=left)


def _code(document: Any, block: Any) -> str:
    """The line of a program that defines a name, without what decorates it."""
    lines = [squash(x) for x in document.text.text[block.start:block.end].splitlines()]
    return next((x for x in lines if x and not x.startswith("@")), "")


def _part(document: Any, transcript: Any, block: Any) -> dict[str, Any]:
    attrs = block.attrs
    row = {"at": document.where(block.start, block.end), "form": block.form, "text": squash(block.text) or (_code(document, block) if "symbol" in attrs else "" if block.form != "value" else str(attrs.get("value"))), "under": list(block.heading)}
    row |= {k: attrs[k] for k in ("level", "row", "column", "key", "symbol") if attrs.get(k) is not None}
    if document.place is None:
        row["lines"] = [document.text.line_of(x) for x in (block.start, max(block.start, block.end - 1))]
    if transcript is not None and (sure := transcript.area(block.start, block.end).confidence) is not None:
        row["confidence"] = sure
    return row
