"""Findings as SARIF 2.1.0, for editors and code hosts. One result is one finding with all of its places.

What the format cannot say is counted in the properties of the run: findings that are done, open questions, and what a selection or an audience leaves out.
"""
from __future__ import annotations

from collections.abc import Iterable, Mapping
import json
import re
from types import MappingProxyType
from typing import Any
from urllib.parse import quote

from .document import spoken
from .machine import visible
from .texts import Words
from .view import Finding, Place, Report, Spot, scope_text

SCHEMA, VERSION = "https://json.schemastore.org/sarif-2.1.0.json", "2.1.0"
LEVELS = {"Critical": "error", "High": "error", "Medium": "warning", "Low": "note"}
SHOWN = ("open", "triaged", "proposed", "applied", "awaiting_verification", "deferred", "accepted", "uncompared")
SINCE = {"new": "new", "reopened": "new", "corrected": "updated", "accepted": "updated"}
TOP = "%SRCROOT%"
_LINK = re.compile(r"\[(?=[^\]]*\]\()")
_DONE = re.compile(r"[.!?。؟…][”»)]?$")


def message(text: str) -> dict[str, str]:
    """A viewer takes braces for a gap to fill and `[text](1)` for a link, so both are written the way that means the signs themselves."""
    return {"text": _LINK.sub(r"\\[", visible(text).replace("\\", "\\\\") if _LINK.search(text) else visible(text)).replace("{", "{{").replace("}", "}}")}


def sentence(*parts: str) -> str:
    return " ".join(p if _DONE.search(p) else f"{p}." for p in (" ".join(x.split()) for x in parts) if p)


def location(spot: Spot, roots: Mapping[str, str] = MappingProxyType({}), *, snippet: str = "", about: Mapping[str, Any] | None = None) -> dict[str, Any]:
    region = {"startLine": spot.start_line, **({"endLine": spot.end_line} if spot.end_line else {}), **({"snippet": {"text": visible(snippet)}} if snippet else {})} if spot.start_line else {}
    named = [x for x in (spot.pointer, " > ".join(spot.heading), f"page {spot.page}" if spot.page else "") if x]
    uri, base = (roots[spot.source] + spot.path, TOP) if spot.source in roots else (spot.path, spot.source)
    return {**({"physicalLocation": {"artifactLocation": {"uri": quote(uri, safe="/"), "uriBaseId": base}, **({"region": region} if region else {})}} if spot.path else {}),
            **({"logicalLocations": [{"fullyQualifiedName": visible(x)} for x in (named or [spot.source])]} if named or not spot.path else {}), **({"properties": dict(about)} if about else {})}


class Writer:
    def __init__(self, report: Report, roots: Mapping[str, str] | None = None):
        """`roots` are the folders of the sources in one repository. Paths then start at its top, as the services that show them beside the code expect."""
        self.report, self.words, self.roots = report, Words("en"), roots or {}
        self.places, self.answers, self.proofs = {p.id: p for p in report.places}, {a.id: a for a in report.answers}, {p.id: p for p in report.proofs}
        self.fixes = {c.id: c.correction for c in report.causes if c.correction}
        self.shown = [f for f in report.findings if f.status in SHOWN]
        self.types = list(dict.fromkeys(f.type for f in self.shown))

    def kind(self, item: str) -> str:
        area, _, rest = item.partition("/")
        difference = self.words.name("difference", rest) if area in ("translation", "publication") else None
        return f"{self.words.name('owner', area)}: {difference}" if difference else self.words.name("type", item) or item

    def rule(self, kind: str) -> dict[str, Any]:
        worst = min((LEVELS[f.severity] for f in self.shown if f.type == kind), key=("error", "warning", "note").index)
        return {"id": visible(kind), "shortDescription": message(sentence(self.kind(kind))), "defaultConfiguration": {"level": worst}}

    def place(self, item: Place) -> dict[str, Any]:
        about = {"statement": item.id, "language": item.language, **({"stated": spoken(self.words.value(item.stated), "ltr")} if item.stated else {}), **({"scope": scope_text(item.scope)} if item.scope != type(item.scope)() else {})}
        return location(item.spot, self.roots, snippet=(item.today.text if item.today else item.text) if item.kind == "statement" else "", about=about)

    def related(self, item: Finding) -> Iterable[dict[str, Any]]:
        cited = dict.fromkeys(e for a in item.answers for e in self.answers[a].evidence)
        for number, proof in enumerate((self.proofs[e] for e in cited), 1):
            seen = spoken(self.words.value(proof.observed), "ltr") if proof.observed else ""
            yield {"id": number, **location(proof.spot, self.roots, snippet=proof.excerpt, about={"evidence": proof.id}), "message": message(sentence(f"Evidence: {seen}" if seen else "Evidence"))}

    def result(self, item: Finding) -> dict[str, Any]:
        changes = [f"{self.words.name('difference', d.kind) or d.kind}: {' instead of '.join(f'“{x}”' for x in (d.shown, d.written) if x)}" for d in item.differences if d.shown or d.written]
        text = sentence(f"{self.kind(item.type)}: “{item.title}”" if item.type in ("contradiction", "conflict") else item.title, item.detail, *([] if item.detail else changes), *(["Found by rules, not judged yet"] if self.report.doubted(item) else ["Judged by AI"] if item.judged == "ai" else []))
        shared, hidden = self.report.shared, self.report.hides
        about: dict[str, Any] = {"finding": item.id, "status": item.status, "severity": item.severity, "questions": list(item.questions), "judgedBy": item.judged, **({"judged": False} if self.report.doubted(item) else {}), **({} if hidden("owners") else {"owner": item.owner}),
                                 **{k: x for k, x in (("impact", item.impact), ("suggestedFix", item.fix), ("reason", item.reason), ("cause", item.cause), ("supersedes", item.supersedes), ("origin", item.origin), ("earlierAudit", item.audit), ("became", item.became)) if x}}
        fix = self.fixes.get(item.cause or "")
        if fix and (words := fix.among(item.places).words):
            about["correction"] = {"status": fix.status, "words": [{"statement": x.place, "before": x.before, "after": x.after} for x in words]}
        related = list(self.related(item))
        return {"ruleId": visible(item.type), "ruleIndex": self.types.index(item.type), "level": LEVELS[item.severity], "message": message(text), "locations": [self.place(self.places[p]) for p in item.places],
                **({"relatedLocations": related} if related else {}), **({"partialFingerprints": {"kazproofFinding/v1": item.id}} if not (shared and hidden("ids")) else {}),
                **({"baselineState": SINCE.get(item.since or "", "unchanged")} if self.report.since else {}),
                **({"suppressions": [{"kind": "external", "status": "accepted", **({"justification": visible(item.reason)} if item.reason else {})}]} if item.status in ("accepted", "uncompared") else {}), "properties": about}  # Neither is something to correct now.

    def run(self) -> dict[str, Any]:
        report = self.report
        left = {"closedFindings": sum(f.status == "closed" for f in report.findings), "withdrawnFindings": sum(f.status == "withdrawn" for f in report.findings), "openQuestions": len(report.open)}
        notes = [{"level": "warning", "message": message("The audit is incomplete. More may be wrong than these results show.")}] if not report.whole else []
        if report.unjudged:
            notes.append({"level": "warning", "message": message(f"{report.unjudged} of these results were found by rules and nobody judged them yet. Rules compare words and numbers and can be wrong.")})
        about = {"moment": report.moment, "complete": report.complete, **({"waiting": True} if report.waiting else {}), "baseline": report.baseline.id if report.baseline else None, "comparedWith": report.since.id if report.since else None, "selection": {k: list(x) for k, x in report.selection.items()},
                 "leftOutBySelection": dict(report.left_out), "notInThisFile": {k: n for k, n in left.items() if n}, "sources": [{"name": s.name, **({"revision": s.revision} if s.revision else {})} for s in report.sources],
                 **({"shownTo": list(report.shown_to)} if report.shown_to else {}), **({"audience": report.shared.audience, "leftOutForAudience": list(report.shared.hidden)} if report.shared else {})}
        used = dict.fromkeys(x.spot.source for f in self.shown for x in (*(self.places[p] for p in f.places), *(self.proofs[e] for a in f.answers for e in self.answers[a].evidence)))
        return {"tool": {"driver": {"name": "KazProof", "version": report.release, "rules": list(map(self.rule, self.types))}}, "automationDetails": {"id": f"kazproof/{quote(report.project, safe='')}/"},
                "invocations": [{"executionSuccessful": True, **({"toolExecutionNotifications": notes} if notes else {})}], "originalUriBaseIds": {name: {"description": message(f"The root folder or address of the source {name}." if name != TOP else "The top folder of the repository.")} for name in dict.fromkeys(TOP if x in self.roots else x for x in used)},
                "columnKind": "unicodeCodePoints", "language": "en", "results": list(map(self.result, self.shown)), "properties": about}


def write(report: Report, roots: Mapping[str, str] | None = None) -> str:
    return json.dumps({"$schema": SCHEMA, "version": VERSION, "runs": [Writer(report, roots).run()]}, ensure_ascii=False, indent=1) + "\n"
