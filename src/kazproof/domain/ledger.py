"""Legacy ID and ledger invariants. Keep the original rows intact for inspection."""
from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
import hashlib
import json
from typing import Any
import unicodedata

Row = dict[str, Any]
Index = dict[str, Row]
SEVERITIES = ("Critical", "High", "Medium", "Low")


def normalize(value: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", value).casefold().split())


def encode(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def short_hash(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()[:16]


def claim_id(doc: str, claim: str) -> str:
    """Compatibility ID only. It deliberately excludes location and scope."""
    return doc + "#" + short_hash(normalize(claim))


def required(row: Row, key: str) -> str:
    value = row.get(key)
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"missing or empty string field {key}")
    return value


def unique(rows: Iterable[Row], key: str) -> Index:
    result = {}
    for row in rows:
        value = required(row, key)
        if value in result:
            raise ValueError(f"duplicate {key} in ledger")
        result[value] = row
    return result


def positive(value: Any) -> bool:
    return type(value) is int and value > 0


def citation(token: str) -> tuple[str, int]:
    path, _, number = token.rpartition(":")
    if not path.strip() or not number.isdecimal() or int(number) < 1:
        raise ValueError("invalid evidence reference, expected path:line")
    return path, int(number)


def strings(value: Any, label: str) -> list[str]:
    if not isinstance(value, list) or any(
        not isinstance(x, str) or not x.strip() for x in value
    ):
        raise ValueError(f"{label} must be an array of non-empty strings")
    return value


def check_claim(row: Row, pages: Index) -> None:
    doc = required(row, "doc")
    if doc not in pages or required(row, "lang") != pages[doc]["lang"]:
        raise ValueError("missing coverage or inconsistent language")
    if row["id"] != claim_id(doc, required(row, "claim")):
        raise ValueError("claim ID mismatch")
    required(row, "verdict")
    if "source" in row:
        required(row, "source")
    other = row.get("also_at", [])
    if not isinstance(other, list) or not all(positive(n) for n in [row.get("line"), *other]):
        raise ValueError("expected positive claim line numbers")
    for token in strings(row.get("evidence"), "evidence"):
        citation(token)
    strings(row.get("evidence_files", []), "evidence_files")
    strings(row.get("truth_ids", []), "truth_ids")


def validate_reuse(row: Row, claims: Index, pages: Index) -> None:
    for key in ("english_claim_id", "repo_claim_id"):
        if key not in row:
            continue
        source = claims.get(required(row, key))
        if (not source or source is row or source["verdict"] != row["verdict"]
                or pages[source["doc"]]["status"] != "CHECKED"
                or (key == "english_claim_id" and source["lang"] != "en")):
            raise ValueError(f"invalid {key} reuse")


def validate_chains(claims: Index) -> None:
    """Reused verdicts must end at a claim that was judged itself."""
    settled: set[str] = set()
    for start in claims:
        trail: set[str] = set()
        pending = [(start, False)]
        while pending:
            name, leaving = pending.pop()
            if leaving:
                trail.discard(name)
                settled.add(name)
                continue
            if name in trail:
                raise ValueError(f"circular verdict reuse at {name}")
            if name in settled:
                continue
            trail.add(name)
            pending.append((name, True))
            pending += [(claims[name][k], False) for k in ("english_claim_id", "repo_claim_id") if k in claims[name]]


@dataclass
class Ledger:
    claims: Index
    findings: Index
    withdrawn: Index
    pages: Index

    def validate(self) -> None:
        if not self.pages:
            raise ValueError("empty coverage")
        for page in self.pages.values():
            required(page, "lang")
            if page.get("status") not in ("PARTIAL", "CHECKED"):
                raise ValueError("invalid coverage status")
        for row in self.claims.values():
            check_claim(row, self.pages)
        for row in self.claims.values():
            validate_reuse(row, self.claims, self.pages)
        validate_chains(self.claims)
        if {i for i, c in self.claims.items() if c["verdict"] != "TRUE"} != self.findings.keys():
            raise ValueError("non-TRUE claim and finding IDs differ")
        if not self.withdrawn.keys() <= self.findings.keys():
            raise ValueError("withdrawal has no finding")
        for withdrawal in self.withdrawn.values():
            required(withdrawal, "reason")
        for key, item in self.findings.items():
            if not positive(item.get("line")) or any(item.get(k) != self.claims[key].get(k)
                   for k in ("doc", "line", "lang", "claim", "severity", "verdict")):
                raise ValueError("finding identity mismatch")
            if item.get("severity") not in SEVERITIES or item.get("fix_in") not in ("docs", "product"):
                raise ValueError("invalid severity or owner")
            required(item, "topic")
            required(item, "actual")
            if "withdrawn" in item and item["withdrawn"] is not (key in self.withdrawn):
                raise ValueError("inconsistent withdrawal status")
        counts = {
            "claims": Counter(c["doc"] for c in self.claims.values()),
            "findings": Counter(f["doc"] for f in self.active()),
        }
        for doc, page in self.pages.items():
            for field, totals in counts.items():
                if field in page and page[field] != str(totals[doc]):
                    raise ValueError(f"coverage count mismatch for {field}")

    def active(self) -> Iterable[Row]:
        return (r for i, r in self.findings.items() if i not in self.withdrawn)

    def groups(self) -> dict[str, list[str]]:
        """Heuristic review buckets. Never merge or close original occurrences."""
        buckets = defaultdict(list)
        for item in self.active():
            key = (item["fix_in"], normalize(item["topic"]), normalize(item["actual"]))
            buckets["G-" + short_hash(encode(key))].append(item["id"])
        return {k: sorted(v) for k, v in sorted(buckets.items())}

    def conflicts(self) -> list[list[str]]:
        outcomes = defaultdict(lambda: defaultdict(list))
        for key, row in self.claims.items():
            identity = (row["lang"], normalize(row["claim"]))
            outcomes[identity][row["verdict"]].append(key)
        return sorted(sorted(i for ids in values.values() for i in ids)
                      for values in outcomes.values() if len(values) > 1)

    def totals(self) -> Row:
        active = list(self.active())
        checked = sum(p["status"] == "CHECKED" for p in self.pages.values())
        return dict(claims=len(self.claims), checked=checked, partial=len(self.pages) - checked,
                    open_findings=len(active), withdrawn=len(self.withdrawn),
                    severity=dict(Counter(r["severity"] for r in active)),
                    fix_in=dict(Counter(r["fix_in"] for r in active)))
