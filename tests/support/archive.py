"""Build a fictional two-pass audit archive with known totals. Nothing here comes from a real audit."""
from __future__ import annotations

import csv
import hashlib
import io
import json
from pathlib import Path
import zipfile

RETENTION_EN = "Retention is 30 days."
RETENTION_AR = "مدة الاحتفاظ ٣٠ يومًا."
EXPORT = "Run the export command."


def jsonl(rows: list[dict]) -> bytes:
    return "".join(json.dumps(r, ensure_ascii=False, sort_keys=True) + "\n" for r in rows).encode("utf-8")


def table(rows: list[dict]) -> bytes:
    out = io.StringIO()
    writer = csv.DictWriter(out, list(rows[0]), lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    return out.getvalue().encode("utf-8")


def claim(ident: str, doc: str, line: int, text: str, verdict: str, evidence: list[str], lang: str = "en", **extra) -> dict:
    return dict(id=ident, doc=doc, lang=lang, line=line, claim=text, verdict=verdict, evidence=evidence, **extra)


def members() -> dict[str, bytes]:
    """Pass 1 finds the stale value. Pass 2 fixes one text, withdraws a finding and samples an old page."""
    first = [
        claim("C-1", "guide.md", 2, RETENTION_EN, "FALSE", ["product:settings.toml:2"], severity="High"),
        claim("C-2", "guide.ar.md", 2, RETENTION_AR, "FALSE", ["product:settings.toml:2"], "ar", severity="High", also_at=[9]),
        claim("C-3", "guide.md", 3, EXPORT, "TRUE", ["product:commands.txt:1"], reviewer_note="checked twice"),
        claim("C-4", "archive.md", 2, EXPORT, "TRUE", ["product:commands.txt:1"], limited_check=True),
        claim("C-5", "guide.md", 4, "Exports open in any browser.", "FALSE", ["product:commands.txt:1"], severity="Low"),
    ]
    second = [
        claim("C-1", "guide.md", 2, "Retention is 14 days.", "TRUE", ["product:settings.toml:2"], severity=None),
        claim("C-2", "guide.ar.md", 2, RETENTION_AR, "FALSE", ["product:settings.toml:2"], "ar", severity="Critical", also_at=[9],
              inherited_from="pass-1"),
        claim("C-3", "guide.md", 3, EXPORT, "TRUE", ["product:commands.txt:1"], reviewer_note="checked twice"),
        claim("C-5", "guide.md", 4, "Exports open in any browser.", "FALSE", ["product:commands.txt:1"], severity="Low"),
        claim("C-6", "guide.md", 5, "Support answers in one day.", "UNVERIFIED", [], severity="Medium"),
    ]
    return {
        "pass-1/claims.jsonl": jsonl(first),
        "pass-1/findings.jsonl": jsonl([
            dict(id="F-1", claim_id="C-1", severity="High", fix_in="docs", topic="Retention", actual="14 days", suggested_fix="Say 14"),
            dict(id="F-2", claim_id="C-2", severity="High", fix_in="docs", topic="Retention", actual="14 days", suggested_fix="Say 14"),
            dict(id="F-5", claim_id="C-5", severity="Low", fix_in="product", topic="Browser", actual="Not in one browser")]),
        "pass-1/coverage.csv": table([
            dict(doc="guide.md", lang="en", status="CHECKED", review_range="1-5"),
            dict(doc="guide.ar.md", lang="ar", status="CHECKED", review_range="1-9"),
            dict(doc="archive.md", lang="en", status="PARTIAL", review_range="1-2")]),
        "pass-2/claims.jsonl": jsonl(second),
        "pass-2/findings.csv": table([
            dict(id="F-2", claim_id="C-2", severity="Critical", fix_in="docs", topic="Retention", actual="14 days", group="G-1"),
            dict(id="F-5", claim_id="C-5", severity="Low", fix_in="product", topic="Browser", actual="Not in one browser", group="G-2"),
            dict(id="F-6", claim_id="C-6", severity="Medium", fix_in="legal", topic="Support", actual="No measurement", group="G-2")]),
        "pass-2/withdrawn.jsonl": jsonl([dict(id="F-5", reason="The tested browser was outside the stated scope.")]),
        "pass-2/coverage.csv": table([
            dict(doc="guide.md", lang="en", status="CHECKED", review_range="1-6", sample=""),
            dict(doc="guide.ar.md", lang="ar", status="PARTIAL", review_range="1-9", sample="yes")]),
        "pass-2/groups.jsonl": jsonl([dict(id="G-1", title="Retention default", members=["F-2"], owner="docs"),
                                      dict(id="G-2", title="Unmeasured promises", members=["F-5", "F-6"], owner="docs")]),
    }


def manifest(files: dict[str, bytes], **changes) -> dict:
    data = {
        "format": "kazproof.audit-archive", "schema": 1, "archive": "sample-audit", "languages": ["en", "ar"],
        "namespaces": {"documents": "help", "product": "product"},
        "owners": {"legal": "policy"},
        "passes": [
            {"id": "pass-1", "performed_at": "2027-05-01T00:00:00Z", "scope": "full", "revisions": {"product": "2"},
             "members": {"claims": "pass-1/claims.jsonl", "findings": "pass-1/findings.jsonl", "coverage": "pass-1/coverage.csv"},
             "declared": {"claims": 5, "findings": 3, "withdrawn": 0, "severity": {"High": 2, "Low": 1}}},
            {"id": "pass-2", "performed_at": "2027-06-01T00:00:00Z", "scope": "sample", "predecessor": "pass-1",
             "limits": ["Archived pages were not repeated."], "revisions": {"product": "2"},
             "members": {"claims": "pass-2/claims.jsonl", "findings": "pass-2/findings.csv", "withdrawals": "pass-2/withdrawn.jsonl",
                         "coverage": "pass-2/coverage.csv", "groups": "pass-2/groups.jsonl"},
             "declared": {"claims": 5, "findings": 3, "withdrawn": 1, "owner": {"docs": 1, "policy": 1}, "groups": 2}}],
        "files": {name: {"bytes": len(body), "sha256": hashlib.sha256(body).hexdigest()} for name, body in sorted(files.items())},
    }
    return {**data, **changes}


def build(files: dict[str, bytes] | None = None, **changes) -> dict[str, bytes]:
    files = members() if files is None else files
    return {**files, "archive.json": json.dumps(manifest(files, **changes), ensure_ascii=False).encode("utf-8")}


def write_folder(target: Path, content: dict[str, bytes]) -> Path:
    for name, body in content.items():
        path = target / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(body)
    return target


def write_zip(target: Path, content: dict[str, bytes]) -> Path:
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, body in content.items():
            archive.writestr(name, body)
    return target
