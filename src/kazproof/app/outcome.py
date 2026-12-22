"""The single result shape shared by the CLI, agents, automation and the dashboard."""
from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from typing import Any, Literal

from ..domain.wire import plain

SCHEMA = 1
EXIT = {"ok": 0, "findings": 1, "incomplete": 3}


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

    @property
    def exit_code(self) -> int:
        """Missing evidence outranks policy findings, which outrank success."""
        if self.completeness != "complete":
            return EXIT["incomplete"]
        return EXIT[self.status]

    def envelope(self) -> dict[str, Any]:
        return {"schema": SCHEMA, "command": self.command, "status": self.status, "completeness": self.completeness,
                "run": self.run, "revisions": plain(self.revisions), "result": plain(self.result),
                "diagnostics": plain(self.diagnostics), "suppressed": self.suppressed, "artifacts": list(self.artifacts)}


def printable(text: str) -> str:
    """Neutralize control and direction-override characters from untrusted content on a console."""
    return "".join(c if c.isprintable() and c not in "\u202a\u202b\u202c\u202d\u202e\u2066\u2067\u2068\u2069" else "?"
                   for c in text)


def table(rows: Iterable[tuple[str, object]]) -> list[str]:
    rows = [(k, printable(str(v))) for k, v in rows]
    width = max((len(k) for k, _ in rows), default=0)
    return [f"{k:<{width}}  {v}" for k, v in rows]
