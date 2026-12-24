"""Build a fictional two-pass audit archive with known totals. Nothing here comes from a real audit."""
from __future__ import annotations

from collections import Counter
from collections.abc import Iterator
import csv
import hashlib
import io
import json
from pathlib import Path
from typing import Any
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


PER_PAGE = 25
LARGE = """schema = 1
project = "large-audit"
languages = ["en"]
as_of = "2027-07-01T00:00:00Z"

[[sources]]
id = "product"
kind = "files"
root = "product"
role = "behavior"
readers = ["builders"]

[[sources]]
id = "help"
kind = "files"
root = "help"
role = "publication"
"""


class Large:
    """An archive with any number of claims. Every tenth one was looked at again in a second pass, which corrected some errors and withdrew others."""

    def __init__(self, claims: int):
        self.claims = claims
        self.first = {n: "FALSE" if n % 12 == 0 else "UNVERIFIED" if n % 20 == 1 else "TRUE" for n in range(claims)}
        self.second = {n: "TRUE" if self.first[n] == "FALSE" and n % 40 == 0 else self.first[n] for n in range(0, claims, 10)}
        self.withdrawn = [n for n, verdict in self.second.items() if verdict == "FALSE" and n % 240 == 60]

    def text(self, n: int) -> str:
        return f"Parcels of route {n} are kept for {n % 80 + 3} days."

    @staticmethod
    def page(n: int) -> str:
        return f"{n // PER_PAGE // 200:03}/page-{n // PER_PAGE:06}.md"

    def rows(self, verdicts: dict[int, str]) -> Iterator[dict]:
        for n, verdict in verdicts.items():
            extra = {"severity": ("High", "Medium", "Low")[n // 12 % 3]} if verdict == "FALSE" else {}
            yield claim(f"C-{n:06}", self.page(n), n % PER_PAGE * 2 + 3, self.text(n), verdict, [] if verdict == "UNVERIFIED" else [f"product:routes.txt:{n % 1000 + 1}"], **extra)

    def findings(self, verdicts: dict[int, str]) -> list[dict]:
        return [dict(id=f"F-{n:06}", claim_id=f"C-{n:06}", severity=("High", "Medium", "Low")[n // 12 % 3], fix_in="docs", topic="Retention", actual=f"{n % 80 + 4} days", suggested_fix="Correct the number")
                for n, verdict in verdicts.items() if verdict == "FALSE"]

    @property
    def truth(self) -> dict[str, Any]:
        """What a workspace has to say after the import. A withdrawn error is no error any more, and an error that is gone in the second pass is closed."""
        last = {**self.first, **self.second}
        false = [n for n, verdict in last.items() if verdict == "FALSE"]
        return {"claims": self.claims, "verdicts": dict(sorted(Counter({"TRUE": "supported", "FALSE": "contradicted", "UNVERIFIED": "insufficient"}[v] for v in last.values()).items())),
                "findings": {"closed": len(self.findings(self.first)) - len(false), "open": len(false) - len(self.withdrawn), "withdrawn": len(self.withdrawn)}}

    def write(self, root: Path) -> Path:
        """The project with its pages and, beside it, the archive. Returns the folder of the archive."""
        passes, files = [], {}
        for number, verdicts in enumerate((self.first, self.second), 1):
            name, pages = f"pass-{number}", sorted({self.page(n) for n in verdicts})
            files[f"{name}/claims.jsonl"] = jsonl(list(self.rows(verdicts)))
            files[f"{name}/findings.jsonl"] = jsonl(self.findings(verdicts))
            files[f"{name}/coverage.csv"] = table([dict(doc=p, lang="en", status="CHECKED" if number == 1 else "PARTIAL", review_range=f"1-{PER_PAGE * 2 + 1}") for p in pages])
            passes.append({"id": name, "performed_at": f"2027-0{4 + number}-01T00:00:00Z", "scope": ("full", "sample")[number - 1], "revisions": {"product": "2"},
                           "members": {k: f"{name}/{k}.{'csv' if k == 'coverage' else 'jsonl'}" for k in ("claims", "findings", "coverage")}, "declared": {"claims": len(verdicts), "findings": len(self.findings(verdicts))}})
        files["pass-2/withdrawn.jsonl"] = jsonl([dict(id=f"F-{n:06}", reason="The route had been closed.") for n in self.withdrawn])
        passes[1].update(predecessor="pass-1", members={**passes[1]["members"], "withdrawals": "pass-2/withdrawn.jsonl"})
        write_folder(root, {"project.toml": LARGE.encode(), "product/routes.txt": "".join(f"route {n}\n" for n in range(1000)).encode(),
                            **{f"help/{self.page(n)}": ("# Parcels\n\n" + "\n".join(f"{self.text(k)}\n" for k in range(n, min(n + PER_PAGE, self.claims)))).encode() for n in range(0, self.claims, PER_PAGE)}})
        return write_folder(root / "audit", build(files, archive="large-audit", languages=["en"], owners={}, passes=passes))
