"""In-memory page review proposals. No writes, publication or coverage changes."""
from __future__ import annotations

from copy import deepcopy

from ..domain.ledger import SEVERITIES, Ledger, Row, check_claim, citation, claim_id, positive, required


class PageReview:
    """Build a draft using explicit line counts and already loaded records."""

    def __init__(self, ledger: Ledger, doc: str, line_counts: dict[str, int]):
        if doc not in ledger.pages or not positive(line_counts.get(doc)):
            raise ValueError("expected a covered document and its line count")
        if not all(positive(count) for count in line_counts.values()):
            raise ValueError("invalid line count")
        self.doc = doc
        self._limits = dict(line_counts)
        self._page = dict(ledger.pages[doc])
        self._prior = {
            i: deepcopy(ledger.findings.get(i, row))
            for i, row in ledger.claims.items() if row["doc"] == doc
        }
        for key in self._prior.keys() & ledger.withdrawn.keys():
            self._prior[key].update(withdrawn=True, withdrawal_reason=ledger.withdrawn[key]["reason"])
        self._cases: dict[str, Row] = {}

    def _validate(self, row: Row) -> None:
        check_claim(row, {self.doc: self._page})
        path = row.get("source", self.doc)
        if any(n > self._limits.get(path, 0) for n in (row["line"], *row.get("also_at", []))):
            raise ValueError("claim outside known line range")
        if not row["evidence"]:
            raise ValueError("draft requires cited evidence")
        for ref in row["evidence"]:
            source, line = citation(ref)
            if line > self._limits.get(source, 0):
                raise ValueError("evidence outside known line range")

    def recheck(self, key: str) -> None:
        if key not in self._prior or key in self._cases:
            raise ValueError("expected one unstaged prior claim from this page")
        row = deepcopy(self._prior[key])
        self._validate(row)
        self._cases[key] = dict(row, rechecked=True)

    def add(self, line: int, text: str, evidence: list[str], *, verdict: str = "TRUE",
            severity: str | None = None, topic: str | None = None, actual: str | None = None,
            suggested_fix: str | None = None, fix_in: str | None = None) -> str:
        key = claim_id(self.doc, text)
        row = dict(id=key, doc=self.doc, lang=self._page["lang"], line=line, claim=text,
                   evidence=evidence, verdict=verdict, severity=severity)
        self._validate(row)
        row["evidence"] = list(dict.fromkeys(evidence))
        row["evidence_files"] = sorted({citation(token)[0] for token in evidence})
        if verdict != "TRUE":
            if severity not in SEVERITIES or fix_in not in ("docs", "product"):
                raise ValueError("finding requires severity and owner")
            row.update(topic=topic, actual=actual, suggested_fix=suggested_fix, fix_in=fix_in)
            for field in ("topic", "actual", "suggested_fix"):
                required(row, field)
        elif any(v is not None for v in (severity, topic, actual, suggested_fix, fix_in)):
            raise ValueError("TRUE claims cannot carry a proposed finding")

        existing = self._cases.get(key, self._prior.get(key))
        if existing is not None:
            identity = ("claim", "verdict", "severity", "topic", "actual", "fix_in", "suggested_fix")
            if any(existing.get(k) != row.get(k) for k in identity) or existing.get("withdrawn"):
                raise ValueError("conflicting claim or disposition needs independent review")
            merged = deepcopy(existing)
            if key in self._prior:
                merged["rechecked"] = True
            if line != merged["line"]:
                merged["also_at"] = sorted(set(merged.get("also_at", [])) | {line})
            merged["evidence"] = list(dict.fromkeys(merged["evidence"] + row["evidence"]))
            merged["evidence_files"] = sorted(
                set(merged.get("evidence_files", [])) | set(row["evidence_files"])
            )
            self._validate(merged)
            row = merged
        self._cases[key] = row
        return key

    def prepare(self) -> list[Row]:
        if not self._cases or not self._prior.keys() <= self._cases.keys():
            raise ValueError("draft needs claims and every prior ID")
        return deepcopy(sorted(self._cases.values(), key=lambda row: (row["line"], row["id"])))
