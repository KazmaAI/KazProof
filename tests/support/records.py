"""Small fictional records and a fixed clock."""
from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timedelta, timezone

from kazproof.domain import records as r

T0 = "2027-07-01T00:00:00Z"
PROJECT = "sample-help"


class Clock:
    """Deterministic time. Tests move it on purpose."""

    def __init__(self, moment: str = T0):
        self.now = datetime.fromisoformat(moment)

    def __call__(self) -> datetime:
        return self.now

    def advance(self, **delta) -> None:
        self.now += timedelta(**delta)

    @staticmethod
    def at(moment: str) -> datetime:
        return datetime.fromisoformat(moment).astimezone(timezone.utc)


def source(name: str = "help", **changes) -> r.SourceRecord:
    base = r.SourceRecord(id=f"source:{name}", rev=1, project=PROJECT, name=name, connector="files", role="publication")
    return replace(base, **changes)


def claim(name: str = "retention", **changes) -> r.Claim:
    base = r.Claim(id=f"claim:{name}", rev=1, project=PROJECT, text="Retention is 30 days.", language="en",
                   predicate=r.Predicate(subject="retention.days", operator="eq", value=30, unit="day"))
    return replace(base, **changes)


def occurrence(name: str = "help-en", **changes) -> r.Occurrence:
    base = r.Occurrence(id=f"occ:{name}", rev=1, project=PROJECT, claim="claim:retention@1", source="source:help",
                        path="guide.md", locator=r.Locator(start_line=2, end_line=2), language="en")
    return replace(base, **changes)
