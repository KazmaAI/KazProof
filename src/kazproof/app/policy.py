"""Evaluation time and the parts of a project that decide what is right."""
from __future__ import annotations

from typing import Any

from ..domain.errors import InvalidInput
from ..domain.wire import digest, is_time, plain, utc_text
from ..project import Project, Rule
from ..storage.store import Clock
from .capture import source_record


def moment_of(project: Project, value: str | None, clock: Clock) -> str:
    """Evaluation time: the configured instant, an explicit one, or `now`."""
    if value is None:
        return utc_text(project.as_of)
    if value == "now":
        return utc_text(clock())
    if not is_time(value):
        raise InvalidInput("--as-of expects a UTC time such as 2027-07-01T00:00:00Z, or now")
    return value


def rule_wire(rule: Rule) -> dict[str, Any]:
    return {"id": rule.id, "question": rule.question, "within": rule.within, "authority": list(rule.authority), "targets": list(rule.targets),
            "require_approval": rule.require_approval}


def policy_digest(project: Project) -> str:
    """Rules and source meaning. Local paths are left out, so another machine computes the same value."""
    return digest([plain(project.languages), [plain(source_record(project, s)) for s in project.sources],
                   [rule_wire(x) for x in project.rules], *([{"max_age_days": project.max_age_days}] if project.max_age_days else [])])
