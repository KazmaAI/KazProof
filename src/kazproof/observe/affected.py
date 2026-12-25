"""Find every statement that a change of sources, rules, statements or time can touch, with the reason for each."""
from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import Any

from ..domain import records as r
from ..domain.errors import IntegrityError, NotFound
from ..domain.wire import digest
from ..evidence.authority import Authority
from ..evidence.comparisons import historic, shared, sources, spec_from
from ..evidence.links import PAIRED
from ..evidence.view import View
from ..project import Rule
from ..storage.store import Store
from .changes import SourceChange, compare_views
from .graph import Edge, Graph, path_node

AUTHORED = ("claim", "selector", "binding", "occurrence")
EVALUATION = ("audit", "watch", "anchor", "judge")  # Events that only follow statements and never add any.


@dataclass
class Affected:
    """`full` names the reason why everything has to be assessed. Then `occurrences` is not a limit."""

    full: str = ""
    occurrences: dict[str, tuple[Edge, ...]] = field(default_factory=dict)
    sources: list[SourceChange] = field(default_factory=list)
    policy: list[dict[str, Any]] = field(default_factory=list)

    @property
    def quiet(self) -> bool:
        return not (self.full or self.occurrences or self.policy or any(s.changes for s in self.sources))


def rule_from(data: Mapping[str, Any]) -> Rule:
    return Rule(**{**data, "authority": tuple(data["authority"]), "targets": tuple(data["targets"])})


def _policy(base: Mapping[str, Any], now: Mapping[str, Any]) -> list[dict[str, Any]]:
    """Changed meaning of sources, changed rules and another age limit."""
    found = []
    for name in sorted({*base["sources"], *now["sources"]}):
        before, after = base["sources"].get(name), now["sources"].get(name)
        if before != after:
            fields = sorted(k for k in {*(before or {}), *(after or {})} if (before or {}).get(k) != (after or {}).get(k))
            found.append({"kind": "source", "name": name, "change": "removed" if after is None else "added" if before is None else "modified",
                          "fields": fields if before and after else []})
    left, right = ({x["id"]: x for x in side["rules"]} for side in (base, now))
    for name in sorted({*left, *right}):
        if left.get(name) != right.get(name):
            found.append({"kind": "rule", "name": name, "change": "removed" if name not in right else "added" if name not in left else "modified",
                          "before": left.get(name), "after": right.get(name)})
    before, after = ({(x["method"], x["id"]): x for x in side.get("pairs", ())} for side in (base, now))
    for name in sorted({*before, *after}):
        if before.get(name) != after.get(name):
            found.append({"kind": name[0], "name": name[1], "change": "removed" if name not in after else "added" if name not in before else "modified",
                          "fields": sorted(k for k in before[name] if before[name][k] != after[name].get(k)) if name in before and name in after else []})
    limits = [side.get("max_age_days") for side in (base, now)]
    if limits[0] != limits[1]:
        found.append({"kind": "limit", "name": "max_age_days", "change": "removed" if limits[1] is None else "added" if limits[0] is None else "modified",
                      "before": limits[0], "after": limits[1]})
    return found


def _ruled(store: Store, graph: Graph, item: Mapping[str, Any]) -> list[Edge]:
    """Statements that a changed rule covers in its old or new form."""
    edges = {}
    for data in (item["before"], item["after"]):
        if data is None:
            continue
        rule = rule_from(data)
        claims = {graph.record(i).claim for i in store.lookup("question", rule.question, kind="binding")}
        claims |= {r.split_ref(graph.record(r.split_ref(graph.record(i).occurrence)[0]).claim)[0]
                   for i in store.lookup("question", rule.question, kind="decision")}
        for ident in claims:
            if Authority.covers(rule, graph.record(ident)):
                edges[ident] = Edge("scope", f"rule:{rule.id}", ident, f"rule {rule.id} about {rule.question} was {item['change']}")
    return list(edges.values())


def _tests(store: Store) -> list[str]:
    """Recorded runs that show whether the product does what a policy demands."""
    ruling = {s.id for s in store.heads("source") if s.role == "obligation"}
    runs = [s for s in store.heads("selector") if s.form == "receipt"] if ruling else []
    return [s.id for s in runs if any(o.source in ruling for b in store.referrers(s.id, kind="binding") if b.role != "none" for o in store.referrers(b.claim, kind="occurrence", role="claim"))]


def _counterparts(store: Store, graph: Graph, method: str, name: str) -> list[str]:
    return [s.id for source in store.heads("source") for s in graph.trees(source.id) if s.form == "counterpart" and s.key.split(":")[:2] == [method, name]]


def _between(store: Store, source: str, before: str | None, after: str) -> bool:
    """Whether the source was captured more often than once since the evaluation, so that a comparison of both ends misses a state."""
    if before == after:
        return False
    return digest(store.captures(source)[:-1]) != before


def find(store: Store, base: Mapping[str, Any] | None, now: Mapping[str, Any], *, older: Callable[[str], View],
         current: Callable[[str], View | None]) -> Affected:
    if base is None:
        return Affected(full="no earlier evaluation exists")
    result = Affected(policy=_policy(base, now))
    if base["engine"] != now["engine"]:
        result.full = "this release evaluates differently from the one before"
    elif now["moment"] < base["moment"]:
        result.full = "the evaluation time moved back"
    elif base.get("judge", True) != now.get("judge", True):
        result.full = "the judge was switched on" if now.get("judge", True) else "the judge was switched off"
    graph = Graph(store)
    starts: dict[str, tuple[Edge, ...]] = {}
    unsettled: dict[str, list[str]] = {}
    for name in sorted({*base["snapshots"], *now["snapshots"]}):
        source, before = r.named_id("source", name), base["snapshots"].get(name)
        if name not in now["snapshots"] or before == now["snapshots"][name]:
            continue
        try:
            old = older(before) if before else None
        except (NotFound, IntegrityError) as error:
            result.full = result.full or f"the earlier snapshot of {name} is not available: {error}"
            continue
        if store.get(source).role == "behavior":
            starts.update({i: (Edge("run", f"source:{name}", i, "the product has another revision, which its recorded test may not cover"),) for i in _tests(store)})
        change = compare_views(old, current(source), source)
        result.sources.append(change)
        starts.update({path_node(source, p): () for p in change.paths})
        if old is None or change.after is None:
            starts.setdefault(source, (Edge("scope", f"source:{name}", source, "the source was captured for the first time"),))
        if change.trees:
            starts.update({s.id: (Edge("inventory", f"source:{name}", s.id, "the list of files or its gaps changed"),) for s in graph.trees(source)})
        if change.changed:
            unsettled[source] = []
    if unsettled:
        # What was not found before can appear in any changed file of the same source.
        for status in ("missing", "ambiguous", "inaccessible"):
            for ident in store.lookup("unsettled", status):
                record = graph.record(ident)
                node = record if record.kind == "occurrence" else graph.record(record.selector)
                if node.source in unsettled:
                    starts.setdefault(node.id, (Edge("place", node.source, node.id, f"its place was {status} before this source changed"),))
    for data in now.get("pairs", ()):  # Some facts concern every page, such as which pages exist and what they are called.
        spec, about = spec_from(data), (data["method"], data["id"])
        names = [r.named_id("source", n) for n in sources(spec)]
        if any(s.source in names and s.changes for s in result.sources):
            views = [current(n) for n in names]
            olds = [older(ident) if (ident := base["snapshots"].get(n)) else None for n in sources(spec)]
            if None not in views and (None in olds or shared(spec, views, olds)):
                starts.update({i: (Edge("inventory", ":".join(about), i, f"the pages of the {data['method']} or their titles changed"),) for i in _counterparts(store, graph, *about)})
        for name in historic(spec):
            if _between(store, r.named_id("source", name), base.get("captured", {}).get(name), now["captured"][name]):
                starts.update({i: (Edge("scope", f"source:{name}", i, "captures between the two evaluations can explain an old text"),) for i in _counterparts(store, graph, *about)})
    for item in result.policy:
        if item["kind"] in PAIRED:
            starts.update({i: (Edge("scope", f"{item['kind']}:{item['name']}", i, f"the project describes the {item['kind']} differently: {', '.join(item['fields']) or item['change']}"),)
                           for i in _counterparts(store, graph, item["kind"], item["name"])})
        elif item["kind"] == "source":
            node = r.named_id("source", item["name"])
            starts.setdefault(node, (Edge("scope", f"source:{item['name']}", node, f"the meaning of {item['name']} changed: {', '.join(item['fields']) or item['change']}"),))
        elif item["kind"] == "limit":
            starts.update({s.id: (Edge("scope", "limit:max_age_days", s.id, "the age limit of recorded runs changed"),) for s in store.heads("selector") if s.form == "receipt"})
        elif not result.full:
            starts.update({e.target: (e,) for e in _ruled(store, graph, item)})
    for ident in store.changed_since(base["statements"], AUTHORED, ignoring=EVALUATION):
        starts.setdefault(ident if not ident.startswith("binding:") else graph.record(ident).claim,
                          (Edge("statement", "event", ident, "the statement or its evidence was recorded or edited"),))
    for ident in store.due(now["moment"]):
        decision = graph.record(ident)
        target = r.split_ref(decision.occurrence)[0]
        starts.setdefault(target, (Edge("time", f"time:{decision.expires_at}", target, f"a date passed on {decision.expires_at}"),))
    for node, edges in graph.walk(starts).items():
        if node.startswith("occ:"):
            first = starts.get(edges[0].origin if edges else node, ())
            result.occurrences[node] = (*first, *edges)
    return result
