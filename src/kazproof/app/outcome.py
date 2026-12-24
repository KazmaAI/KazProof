"""The single result shape shared by the CLI, agents, automation and the dashboard."""
from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
import re
from typing import Any, Literal

from ..domain.wire import plain

SCHEMA = 1
EXIT = {"ok": 0, "findings": 1, "incomplete": 3}

GAPS = 10  # shown on the console


@dataclass
class Outcome:
    """`lines` is the console view, `result` the complete machine view of the same facts."""

    command: str
    result: Mapping[str, Any]
    lines: list[str] = field(default_factory=list)
    status: Literal["ok", "findings", "incomplete"] = "ok"
    completeness: Literal["complete", "partial", "unknown"] = "complete"
    run: str | None = None
    revisions: Mapping[str, str] = field(default_factory=dict)
    diagnostics: list[Mapping[str, Any]] = field(default_factory=list)
    suppressed: int = 0
    artifacts: list[str] = field(default_factory=list)
    shown_to: tuple[str, ...] = ()  # only what these people or groups may read
    opens: Path | None = None  # a file that the person asked to see at once. It is no part of the result

    @property
    def exit_code(self) -> int:
        """Missing evidence outranks policy findings, which outrank success."""
        if self.completeness != "complete":
            return EXIT["incomplete"]
        return EXIT[self.status]

    def envelope(self) -> dict[str, Any]:
        return {"schema": SCHEMA, "command": self.command, "status": self.status, "completeness": self.completeness,
                "run": self.run, "revisions": plain(self.revisions), "result": plain(self.result),
                "diagnostics": plain(self.diagnostics), "suppressed": self.suppressed, "artifacts": list(self.artifacts), **({"shown_to": list(self.shown_to)} if self.shown_to else {})}


# Joiners and direction marks that Arabic, Persian and Hebrew text needs. They cannot reorder other text.
_KEPT = "\u00ad\u200c\u200d\u200e\u200f\u061c"


def printable(text: str) -> str:
    """One console line. Control characters, line breaks and direction overrides from untrusted content become visible."""
    return "".join(c if c.isprintable() or c in _KEPT else "?" for c in text)


def quoted(path: Path) -> str:
    """A path as a word of a command."""
    text = str(path)
    return f'"{text}"' if re.search(r"[^\w./\\:~-]", text) else text


def shown_at(folder: Path) -> str:
    """Where files were written, from the folder that the person works in."""
    try:
        return folder.resolve().relative_to(Path.cwd()).as_posix()
    except (OSError, ValueError):
        return folder.name


def count(number: int, one: str, many: str | None = None) -> str:
    return f"{number} {one if number == 1 else many or one + 's'}"


def unread_line(gap: Mapping[str, Any], word: str = "Incomplete") -> str:
    """What could not be read. A gap that concerns a whole source has its name or `*` as its subject."""
    where = " ".join(dict.fromkeys(x for x in (gap["source"], gap["subject"]) if x and x != "*"))
    return f"{word}: {where} ({gap['reason']}) {gap['detail']}".rstrip()


def table(rows: Iterable[tuple[str, object]]) -> list[str]:
    rows = [(k, str(v)) for k, v in rows]
    width = max((len(k) for k, _ in rows), default=0)
    return [f"{k:<{width}}  {v}" for k, v in rows]
