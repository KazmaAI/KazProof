"""Reverse edges: complete, explained, finite and rebuildable."""
from __future__ import annotations

from dataclasses import replace
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests")]

from kazproof.domain import records as r
from kazproof.observe.graph import DIRECT, RELATED, Graph, path_node
from kazproof.storage.store import Store
from support.project import ProjectCase, source_toml
from support.records import PROJECT, T0, Clock, claim, occurrence, source


def selector(name: str, form: str = "key", path: str = "settings.toml", key: str | None = "retention.days", **extra) -> r.Selector:
    return r.Selector(id=f"selector:{name}", rev=1, project=PROJECT, source="source:product", form=form, path=path, key=key, **extra)


def binding(name: str, target: str, chosen: str, role: str = "decisive") -> r.Binding:
    return r.Binding(id=f"binding:{name}", rev=1, project=PROJECT, claim=target, selector=chosen, question="behavior", role=role)


class GraphTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.store = Store.create(Path(temp.name) / "state", PROJECT, actor="tester", clock=Clock())
        self.addCleanup(self.store.close)
        same = dict(quote_digest="a" * 64)
        self.save(
            source(), source("product", role="behavior"), claim(), claim("limit", text="Retention is limited."),
            claim("part", parent="claim:retention", predicate=None),
            occurrence(**same), occurrence("help-ar", path="ar/guide.md", language="ar", translation_of="occ:help-en"),
            occurrence("faq", path="faq.md", copy_of="occ:help-ar", **same), occurrence("limit", path="limit.md", claim="claim:limit@1"),
            selector("days"), selector("context", dependency="context", path="readme.md", form="file", key=None),
            selector("files", form="inventory", path="config/*.toml", key="files"),
            selector("gone", form="absence", path="**", key="file:legacy/**"),
            binding("days", "claim:retention", "selector:days"), binding("context", "claim:retention", "selector:context", "context"),
            binding("files", "claim:limit", "selector:files"), binding("gone", "claim:limit", "selector:gone"))
        snapshot = r.Snapshot(id="snapshot:one", rev=1, project=PROJECT, source="source:product", revision="r1", manifest="b" * 64,
                              retrieved_at=T0, adapter="files", adapter_version="1", completeness="complete")
        moved = r.Evidence(id="evidence:days", rev=1, project=PROJECT, selector="selector:days", snapshot="snapshot:one", status="moved",
                           locator=r.Locator(path="new/settings.toml", start_line=1, end_line=1), content_digest="c" * 64)
        decision = r.Decision(id="decision:one", rev=1, project=PROJECT, occurrence="occ:help-en@1", question="behavior", verdict="contradicted",
                              reason="14 days", method="structured", actor="kazproof", decided_at=T0, evidence=("evidence:days@1",),
                              expires_at="2027-08-01T00:00:00Z")
        finding = r.Finding(id="finding:one", rev=1, project=PROJECT, decisions=("decision:one",), type="contradiction", severity="High",
                            title="Retention", impact="Wrong value")
        second = replace(decision, id="decision:two", occurrence="occ:limit@1", expires_at=None)
        other = replace(finding, id="finding:two", decisions=("decision:two",))
        cause = r.Cause(id="cause:one", rev=1, project=PROJECT, title="Default changed", mechanism="One setting", members=("finding:one", "finding:two"),
                        remedy="Correct the text")
        self.save(snapshot, moved, decision, second, finding, other, cause)
        self.graph = Graph(self.store)

    def save(self, *items: r.Record) -> None:
        with self.store.change("seed", actor="tester") as change:
            for item in items:
                change.save(item)

    def reach(self, *starts: str, kinds=DIRECT) -> dict[str, list[str]]:
        found = self.graph.walk(starts, kinds=kinds)
        for node, edges in found.items():
            self.assertTrue(all(e.reason for e in edges))
            self.assertEqual([e.target for e in edges[-1:]], [node] if edges else [])
            self.assertTrue(all(a.target == b.origin for a, b in zip(edges, edges[1:])))
        return {node: [e.kind for e in edges] for node, edges in found.items()}

    def test_every_kind_of_place_reaches_its_consumers(self):
        product = "source:product"
        full = ["binding", "occurrence", "decision", "decision"]
        self.assertEqual(self.reach(path_node(product, "settings.toml"))["finding:one"], ["selector", *full])
        self.assertEqual(self.reach(path_node(product, "new/settings.toml"))["finding:one"], ["place", *full])
        self.assertEqual(self.reach(path_node(product, "readme.md"))["finding:one"], ["context", "context", *full[1:]])
        self.assertEqual(self.reach(path_node(product, "config/new.toml"))["occ:limit"], ["inventory", "binding", "occurrence"])
        self.assertEqual(self.reach(path_node(product, "legacy/old/a.txt"))["occ:limit"], ["inventory", "binding", "occurrence"])
        self.assertEqual(self.reach(path_node("source:help", "guide.md"))["decision:one"], ["statement", "decision"])

    def test_unrelated_places_reach_nothing(self):
        for source_id, path in (("source:product", "other.toml"), ("source:product", "config/deep/new.toml"), ("source:help", "settings.toml"),
                                ("source:product", "guide.md")):
            self.assertEqual(self.reach(path_node(source_id, path)), {path_node(source_id, path): []})

    def test_scope_and_time(self):
        self.assertIn("claim:limit", self.reach("source:product"))
        self.assertIn("finding:one", self.reach("source:help"))
        self.assertEqual(self.store.due("2027-07-31T23:59:59Z"), [])
        self.assertEqual(self.store.due("2027-08-01T00:00:00Z"), ["decision:one"])

    def test_related_edges_terminate_and_stay_apart(self):
        self.assertNotIn("occ:faq", self.reach("occ:help-en"))
        found = self.reach("occ:help-en", kinds=DIRECT | RELATED)
        self.assertEqual((found["occ:help-ar"], found["occ:faq"]), (["translation"], ["duplicate", "duplicate"]))
        self.assertEqual(found["finding:two"], ["decision", "decision", "cause", "cause"])
        found = self.reach("claim:retention", kinds=DIRECT | RELATED)
        self.assertEqual((found["claim:part"], found["claim:limit"]), (["parent"], ["topic", "topic"]))

    def test_every_stored_reference_between_consumers_has_an_edge(self):
        """The exhaustive check: scan all records and compare with the edges the graph offers."""
        expected = set()
        for kind in ("binding", "occurrence", "decision", "finding"):
            for item in self.store.heads(kind):
                if kind == "binding":
                    expected.add((item.selector, item.claim))
                elif kind == "occurrence":
                    expected.add((r.split_ref(item.claim)[0], item.id))
                    expected.add((path_node(item.source, item.path), item.id))
                elif kind == "decision":
                    expected.add((r.split_ref(item.occurrence)[0], item.id))
                else:
                    expected.update((d, item.id) for d in item.decisions)
        offered = {(e.origin, e.target) for start, _ in expected for e in self.graph.outgoing(start) if e.direct}
        self.assertEqual(expected - offered, set())

    def test_newest_revisions_only_and_rebuild(self):
        self.save(replace(self.store.get("selector:days"), path="other.toml", rev=2))
        self.graph = Graph(self.store)
        self.assertEqual(len(self.reach(path_node("source:product", "settings.toml"))), 1)
        self.assertIn("claim:retention", self.reach(path_node("source:product", "other.toml")))
        rows = lambda: sorted(self.store.db.execute("SELECT * FROM lookup").fetchall())  # noqa: E731
        before = rows()
        self.store.db.execute("DELETE FROM lookup WHERE field='path'")
        self.assertIn("the lookup index differs from history, run kazproof workspace rebuild", self.store.problems(content=False))
        self.store.rebuild()
        self.assertEqual(rows(), before)
        self.store.db.execute("INSERT INTO lookup SELECT * FROM lookup LIMIT 1")
        self.assertIn("the lookup index differs from history, run kazproof workspace rebuild", self.store.problems(content=False))


class UsesTests(ProjectCase):
    def test_command_lists_dependents_with_reasons(self):
        self.write("help/guide.md", "Retention is 30 days.\n")
        self.write("product/settings.toml", "[retention]\ndays = 14\n")
        self.write("product/unused.toml", "a = 1\n")
        self.write("claims.toml", '''schema = 1
[[selectors]]
id = "days"
source = "product"
path = "settings.toml"
key = "retention.days"
[[claims]]
id = "retention"
text = "Retention is 30 days."
questions = ["behavior"]
evidence = ["days"]
[[claims.occurrences]]
source = "help"
path = "guide.md"
''')
        self.configure(source_toml("help"), source_toml("product", role="behavior"))
        for command in ("init", "snapshot"):
            self.cli(command, self.config)
        self.cli("claims", self.config, self.base / "claims.toml")
        rows = self.result("uses", self.config, "product/settings.toml")["dependents"]
        self.assertEqual([len(x["path"]) for x in rows], [1, 2, 3])
        self.assertIn("reads key retention.days", self.cli("uses", self.config, "product/settings.toml"))
        self.assertEqual(self.result("uses", self.config, "product/unused.toml")["dependents"], [])
        self.cli("uses", self.config, "product/none.toml", code=2)
        self.cli("uses", self.config, "claim:none", code=2)


if __name__ == "__main__":
    unittest.main()
