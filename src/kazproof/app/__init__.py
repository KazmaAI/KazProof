"""Read-only application operations. No implicit source discovery or writes."""
from __future__ import annotations

from ..domain.ledger import Row, encode, normalize
from ..sources.bundle import Bundle


def summary(bundle: Bundle) -> Row:
    ledger = bundle.ledger
    totals = ledger.totals()
    conflicts = ledger.conflicts()
    unsupported = sorted(key for key, row in ledger.claims.items()
                         if not row["evidence"] and not row.get("evidence_files"))
    blockers = (not ledger.claims or totals["partial"] or totals["open_findings"]
                or conflicts or unsupported)
    return {
        **totals, "groups": ledger.groups(), "conflicts": conflicts, "manifest": bundle.manifest,
        "missing_evidence": unsupported,
        "gate": "PROVISIONAL" if blockers else "READY FOR INDEPENDENT REVIEW",
    }


def find(bundle: Bundle, query: str) -> Row:
    query = normalize(query)
    if not query:
        raise ValueError("provide a non-empty search term")
    records = {}
    for collection in (bundle.facts, bundle.ledger.claims, bundle.ledger.findings):
        for key, row in collection.items():
            if query in normalize(encode(row)):
                records[key] = row
    return {"matches": records}


def focus(bundle: Bundle, doc: str | None = None) -> Row:
    ledger = bundle.ledger
    if doc is None:
        doc = next((p for p, row in ledger.pages.items() if row["status"] == "PARTIAL"), None)
    if doc is None:
        return {"page": None, "claims": [], "findings": [], "withdrawals": []}
    if doc not in ledger.pages:
        raise ValueError("specify an exact document path from coverage.csv")
    claims = sorted((r for r in ledger.claims.values() if r["doc"] == doc),
                    key=lambda row: (row["line"], row["id"]))
    return {
        "page": ledger.pages[doc], "claims": claims,
        "findings": [ledger.findings[r["id"]] for r in claims if r["id"] in ledger.findings],
        "withdrawals": [ledger.withdrawn[r["id"]] for r in claims if r["id"] in ledger.withdrawn],
    }
