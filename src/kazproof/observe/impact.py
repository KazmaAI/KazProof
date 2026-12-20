"""File and old-line impact for recorded claims. Changes are supplied by the caller."""
from __future__ import annotations

from collections import defaultdict, deque
from dataclasses import dataclass
import re

from ..domain.ledger import Row, citation
from ..sources.bundle import Bundle


@dataclass(frozen=True)
class Hunk:
    path: str
    start: int
    count: int

    @classmethod
    def parse(cls, value: str) -> Hunk:
        path, _, numbers = value.rpartition(":")
        if not path.strip() or not re.fullmatch(r"[0-9]+,[0-9]+", numbers):
            raise ValueError("expected PATH:START,COUNT")
        start, count = map(int, numbers.split(","))
        if count and not start:
            raise ValueError("modified lines must start at line 1 or later")
        return cls(path, start, count)

    def touches(self, line: int) -> bool:
        if self.count == 0:
            return line in (self.start, self.start + 1)
        return self.start <= line < self.start + self.count


def impact(bundle: Bundle, changes: list[str], hunks: list[Hunk]) -> Row:
    """Keep citation, direct-file and related reviews disjoint and deterministic."""
    spans = defaultdict(list)
    for hunk in hunks:
        spans[hunk.path].append(hunk)
    changed = set(changes) | set(spans)
    if any(not p.strip() for p in changed):
        raise ValueError("empty change path")
    claims = bundle.ledger.claims
    edges = defaultdict(set)
    indexed = defaultdict(set)
    # Retain namespaced reverse indexes without guessing checkout conventions.
    aliases = defaultdict(set)
    for path, ids in bundle.evidence.items():
        indexed[path].update(ids)
        namespace, sep, relative = path.partition(":")
        if sep and namespace and not relative.startswith("//"):
            aliases[relative].add(path)
    for path, targets in bundle.links.items():
        edges[path].update(targets)
    # Legacy graph nodes may use source:path while coverage uses path alone.
    # Only bridge names that the reverse index actually binds to this document.
    for page in bundle.ledger.pages:
        for alias in aliases.get(page, ()):
            if any(claims[i]["doc"] == page for i in indexed[alias]):
                edges[alias].add(page)
                edges[page].add(alias)
    for row in claims.values():
        for key in ("repo_claim_id", "english_claim_id"):
            if key in row:
                parent = claims[row[key]]["doc"]
                edges[parent].add(row["doc"])
                edges[row["doc"]].add(parent)

    matches = defaultdict(set)
    direct = set()
    reasons = defaultdict(set)
    reached = set(changed)
    for key, row in claims.items():
        doc = row["doc"]
        source = row.get("source", doc)
        anchors = [(source, n) for n in (row["line"], *row.get("also_at", []))]
        anchors.extend(citation(token) for token in row["evidence"])
        paths = {doc, source, *row.get("evidence_files", [])}
        paths.update(p for p, _ in anchors)
        for path in paths & changed:
            indexed[path].add(key)
        for path, line in anchors:
            for target in (path, *aliases.get(path, ())):
                if target != path and key not in indexed[target]:
                    continue
                for span in spans.get(target, ()):
                    if span.touches(line):
                        how = "adjacent insertion" if span.count == 0 else "modified or deleted"
                        matches[key].add(f"{target}:{line} ({how})")

    for path in sorted(changed):
        for key in indexed.get(path, ()):
            direct.add(key)
            page = claims[key]["doc"]
            reasons[page].add(path)
            reached.add(page)

    facts = {key for key, row in bundle.facts.items() if direct.intersection(row["occurrences"])}
    for key in direct:
        facts.update(claims[key].get("truth_ids", []))
    for hint in bundle.hints:
        if hint["truth_id"] in facts:
            reached.add(hint["doc"])
            reasons[hint["doc"]].add("possible reference " + hint["truth_id"])

    pending = deque(sorted(reached))
    while pending:
        current = pending.popleft()
        for target in sorted(edges.get(current, ())):
            if target in reached:
                continue
            reached.add(target)
            reasons[target].add(current)
            pending.append(target)
    related = {key for key, row in claims.items() if row["doc"] in reached} - direct
    unmapped = [p for p in changed if not indexed.get(p) and not edges.get(p)]
    return dict(
        changes=sorted(changed), citation=sorted(matches), direct=sorted(direct - matches.keys()),
        related=sorted(related), unmapped=sorted(unmapped), facts=sorted(facts),
        citation_matches={k: sorted(v) for k, v in matches.items()},
        reasons={k: sorted(v) for k, v in reasons.items()},
        pages=sorted(reached.intersection(bundle.ledger.pages)),
    )
