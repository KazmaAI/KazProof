"""Typed edges between places, evidence, statements and decisions. Every step can say why it exists."""
from __future__ import annotations

from collections import deque
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass

from ..domain import records as r
from ..sources import select
from ..storage.store import Store

DIRECT = frozenset({"selector", "context", "inventory", "place", "statement", "binding", "occurrence", "decision", "scope", "time", "run"})
RELATED = frozenset({"copy", "translation", "duplicate", "parent", "topic", "cause"})


@dataclass(frozen=True)
class Edge:
    kind: str
    origin: str
    target: str
    reason: str

    @property
    def direct(self) -> bool:
        return self.kind in DIRECT


def path_node(source: str, path: str) -> str:
    """`source` is the record ID. A path has no record of its own."""
    return f"path:{source.partition(':')[2]} {path}"


def is_record(node: str) -> bool:
    return node.partition(":")[0] not in ("path", "topic", "text")


def _split(node: str) -> tuple[str, str]:
    source, _, path = node.partition(":")[2].partition(" ")
    return r.named_id("source", source), path


def describe(selector: r.Selector) -> str:
    if selector.form == "counterpart":
        return f"decides what readers get for {selector.context[0]}"
    if selector.form in ("interface", "invocation"):
        return f"helps to define {'the command' if selector.form == 'invocation' else ''} {selector.key}".replace("  ", " ")
    detail = {"quote": "a quoted passage", "lines": "lines", "file": "the file", "bytes": "a byte range", "page": "a page"}.get(selector.form)
    if selector.form in ("inventory", "absence"):
        return f"depends on {'the list of ' if selector.form == 'inventory' else 'the absence of '}{selector.key} in {selector.path}"
    return f"reads {detail or f'{selector.form} {selector.key}'}"


def linked_to(store: Store, selector: str) -> list[r.Binding]:
    return [b for b in store.referrers(selector, kind="binding") if b.role != "none"]


class Graph:
    """Edges are read from the current revisions on demand, so there is no second copy that could be stale."""

    def __init__(self, store: Store):
        self.store = store
        self._records: dict[str, r.Record] = {}
        self._trees: dict[str, list[r.Selector]] = {}
        self._steps: dict[str, Callable[[str], Iterator[Edge]]] = {
            "path": self._path, "source": self._source, "selector": self._selector, "claim": self._claim, "occ": self._occurrence,
            "decision": self._decision, "finding": self._finding, "cause": self._cause, "topic": self._topic, "text": self._text}

    def record(self, ident: str) -> r.Record:
        if ident not in self._records:
            self._records[ident] = self.store.get(ident)
        return self._records[ident]

    def trees(self, source: str) -> list[r.Selector]:
        """Selectors that depend on which files exist, not on one file."""
        if source not in self._trees:
            self._trees[source] = [s for s in map(self.record, self.store.lookup("tree", source, kind="selector"))]
        return self._trees[source]

    def outgoing(self, node: str) -> list[Edge]:
        step = self._steps.get(node.partition(":")[0])
        return sorted(set(step(node)), key=lambda e: (not e.direct, e.kind, e.target, e.reason)) if step else []

    def _path(self, node: str) -> Iterator[Edge]:
        source, path = _split(node)
        for ident in self.store.lookup("path", f"{source} {path}"):
            item = self.record(ident)
            if item.kind == "occurrence":
                yield Edge("statement", node, ident, f"the statement is in {path}")
            elif item.form not in ("inventory", "absence", "statement"):
                yield Edge("context" if item.dependency == "context" else "selector", node, ident, describe(item))
        for ident in self.store.lookup("place", path):
            item = self.record(ident)
            if item.kind == "occurrence" and item.source == source and item.path != path:
                yield Edge("statement", node, ident, f"the statement moved from {item.path} to {path}")
            elif item.kind == "evidence":
                selector = self.record(item.selector)
                if selector.source == source and selector.path != path and selector.form not in ("inventory", "absence", "statement"):
                    yield Edge("place", node, selector.id, f"its evidence moved from {selector.path} to {path}")
        for ident in self.store.lookup("reads", f"{source} {path}", kind="evidence"):
            selector = self.record(self.record(ident).selector)
            yield Edge("selector", node, selector.id, describe(selector))
        for selector in self.trees(source):
            if selector.form in ("interface", "invocation", "counterpart"):
                continue  # The files behind it are known one by one.
            wanted = selector.key.removeprefix("file:") if selector.form == "absence" and selector.key.startswith("file:") else selector.path
            if select.matches(wanted, path):
                yield Edge("inventory", node, selector.id, describe(selector))

    def _source(self, node: str) -> Iterator[Edge]:
        """Only for changed meaning of a source: role, approval, dates or scope."""
        for item in self.store.referrers(node, role="source"):
            if item.kind in ("selector", "occurrence"):
                yield Edge("scope", node, item.id, f"inherits role, approval and scope from {node.partition(':')[2]}")

    def _selector(self, node: str) -> Iterator[Edge]:
        for item in linked_to(self.store, node):
            yield Edge("binding" if item.role == "decisive" else "context", node, item.claim,
                       f"is {'decisive' if item.role == 'decisive' else 'context'} for the question of {item.question}")

    def _claim(self, node: str) -> Iterator[Edge]:
        claim = self.record(node)
        for item in self.store.referrers(node, kind="occurrence", role="claim"):
            yield Edge("occurrence", node, item.id, f"is stated in {item.path}")
        for item in self.store.referrers(node, kind="claim", role="parent"):
            yield Edge("parent", node, item.id, "is a part of this statement")
        if claim.parent:
            yield Edge("parent", node, claim.parent, "is a part of the larger statement")
        if claim.predicate:
            yield Edge("topic", node, f"topic:{claim.predicate.subject}", f"describes {claim.predicate.subject}")

    # Thousands of statements can share a subject or a sentence. A node for each keeps the number of edges linear.

    def _topic(self, node: str) -> Iterator[Edge]:
        subject = node.partition(":")[2]
        for ident in self.store.lookup("subject", subject, kind="claim"):
            yield Edge("topic", node, ident, f"also describes {subject}")

    def _text(self, node: str) -> Iterator[Edge]:
        for ident in self.store.lookup("quote", node.partition(":")[2], kind="occurrence"):
            yield Edge("duplicate", node, ident, "has the same text")

    def _occurrence(self, node: str) -> Iterator[Edge]:
        item = self.record(node)
        for decision in self.store.referrers(node, kind="decision", role="occurrence"):
            yield Edge("decision", node, decision.id, f"was decided for {decision.question}")
        for selector in self.store.referrers(node, kind="selector", role="statement"):
            yield Edge("selector", node, selector.id, f"{item.path} states what governs")
        for kind, name in (("copy", "copy_of"), ("translation", "translation_of")):
            for other in self.store.referrers(node, kind="occurrence", role=name):
                yield Edge(kind, node, other.id, f"{other.path} is a {kind} of this statement")
            if getattr(item, name):
                yield Edge(kind, node, getattr(item, name), f"{item.path} is a {kind} of it")
        if item.quote_digest:
            yield Edge("duplicate", node, f"text:{item.quote_digest}", "consists of this text")

    def _decision(self, node: str) -> Iterator[Edge]:
        for item in self.store.referrers(node, kind="finding", role="decisions"):
            yield Edge("decision", node, item.id, "opened this finding")

    def _finding(self, node: str) -> Iterator[Edge]:
        for item in self.store.referrers(node, kind="cause", role="members"):
            yield Edge("cause", node, item.id, "belongs to this cause")

    def _cause(self, node: str) -> Iterator[Edge]:
        for ident in self.record(node).members:
            yield Edge("cause", node, ident, "has the same cause")

    def walk(self, starts: Iterable[str], *, kinds: frozenset[str] = DIRECT) -> dict[str, tuple[Edge, ...]]:
        """Reachable nodes with their shortest explanation. Visiting each node once ends every cycle."""
        found: dict[str, tuple[Edge, ...]] = dict.fromkeys(sorted(set(starts)), ())
        pending = deque(found)
        while pending:
            node = pending.popleft()
            for edge in self.outgoing(node):
                if edge.kind in kinds and edge.target not in found:
                    found[edge.target] = (*found[node], edge)
                    pending.append(edge.target)
        return found
