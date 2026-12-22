"""Baselines: reproducible, tamper evident, replayable without a source and honest about open work."""
from __future__ import annotations

from pathlib import Path
import shutil
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests")]

from kazproof.domain import records as r
from kazproof.project import load_project
from kazproof.storage.store import Store
from support.project import ProjectCase, rule_toml, source_toml

CLAIMS = """schema = 1
[[selectors]]
id = "days"
source = "product"
path = "settings.toml"
key = "retention.days"
[[claims]]
id = "retention"
text = "Retention is 30 days."
subject = "retention.days"
operator = "eq"
value = 30
unit = "day"
question = "behavior"
evidence = ["days"]
[[claims.occurrences]]
source = "help"
path = "guide.md"
"""


class BaselineTests(ProjectCase):
    def setUp(self):
        super().setUp()
        self.write("help/guide.md", "# Guide\n\nRetention is 30 days.\n")
        self.write("product/settings.toml", "[retention]\ndays = 14\n")
        self.write("claims.toml", CLAIMS)
        self.configure(source_toml("help"), source_toml("product", role="behavior"))
        for command in ("init", "snapshot"):
            self.cli(command, self.config)
        self.cli("claims", self.config, self.base / "claims.toml")

    def freeze(self, *args) -> dict:
        return self.result("baseline", "freeze", self.config, *args)

    def verify(self, *args, code: int = 0) -> dict:
        return self.result("baseline", "verify", self.config, *args, code=code)

    def reasons(self, report: dict) -> set[str]:
        return {b["reason"] for b in report["blockers"]}

    def store(self, readonly: bool = True) -> Store:
        store = Store.open(load_project(self.config).state, readonly=readonly)
        self.addCleanup(store.close)
        return store

    def test_repeated_freeze_is_the_same_baseline(self):
        first, second = self.freeze(), self.freeze("--actor", "somebody")
        self.assertTrue(first["created"])
        self.assertFalse(second["created"])
        self.assertEqual(first["baseline"], second["baseline"])
        self.assertEqual(self.verify()["changed"], [])
        self.write("product/settings.toml", "[retention]\ndays = 30\n")
        self.cli("audit", self.config, code=1)
        later = self.freeze()
        self.assertNotEqual(later["baseline"]["id"], first["baseline"]["id"])
        self.assertEqual(later["baseline"]["parent"], first["baseline"]["id"])
        # The earlier state is still complete and gives the earlier answer.
        self.assertTrue(self.verify(first["baseline"]["id"])["verified"])
        self.write("product/settings.toml", "[retention]\ndays = 14\n")

    def test_the_same_inputs_give_the_same_manifest_elsewhere(self):
        first = self.freeze()["baseline"]
        other = type(self)("freeze")
        other.setUp()
        self.addCleanup(other.doCleanups)
        for name in ("help/guide.md", "product/settings.toml", "claims.toml", "project.toml"):
            self.assertEqual((self.base / name).read_bytes(), (other.base / name).read_bytes())
        found = other.freeze()["baseline"]
        self.assertEqual((found["policy"], found["engine"]), (first["policy"], first["engine"]))

    def test_modified_members_and_content_fail(self):
        item = self.freeze()["baseline"]
        store = self.store(readonly=False)
        decision = next(store.heads("decision"))
        store.db.execute("DROP TRIGGER revision_update")
        body = r.dump(decision).replace("contradicted", "supported")
        store.db.execute("UPDATE revision SET body=? WHERE id=?", (body, decision.id))
        report = self.verify(code=1)
        self.assertEqual(report["problems"], [f"{decision.id}@1 was modified"])
        self.cli("baseline", "promote", self.config, "--approver", "reviewer", code=2)
        store.db.execute("UPDATE revision SET body=? WHERE id=?", (r.dump(decision), decision.id))
        self.assertTrue(self.verify()["verified"])
        blob = store.blobs.path(next(e.blob for e in self.manifest(store).entries if e.path == "settings.toml"))
        saved = blob.read_bytes()
        blob.write_bytes(saved.replace(b"14", b"30"))
        self.assertIn("altered on disk", self.verify(code=1)["problems"][0])
        blob.unlink()
        self.assertIn("missing content", self.verify(code=1)["problems"][0])
        blob.write_bytes(saved)
        store.blobs.path(item["manifest"]).unlink()
        self.cli("baseline", "verify", self.config, code=2)

    def manifest(self, store: Store):
        from kazproof.app.capture import latest_snapshot, manifest_of
        return manifest_of(store, latest_snapshot(store, "source:product"))

    def test_a_wrong_decision_is_found_by_replay(self):
        """A record that is internally consistent but does not follow from its evidence."""
        store = self.store(readonly=False)
        self.cli("audit", self.config, code=1)
        from dataclasses import replace
        decision = next(store.heads("decision"))
        with store.change("tamper", actor="somebody") as change:
            change.save(replace(decision, verdict="supported", reason="Looks fine"))
        self.freeze()
        report = self.verify(code=1)
        self.assertEqual((report["problems"], report["changed"]), ([], [f"{decision.id}: supported is now contradicted"]))

    def test_restored_copy_verifies_without_sources(self):
        self.freeze()
        self.cli("workspace", "backup", self.config, self.base / "saved")
        moved = self.base / "elsewhere"
        moved.mkdir()
        shutil.copy(self.config, moved / "project.toml")
        for name in ("help", "product", ".kazproof"):
            shutil.rmtree(self.base / name)
        self.cli("workspace", "restore", moved / "project.toml", self.base / "saved")
        report = self.result("baseline", "verify", moved / "project.toml")
        self.assertTrue(report["verified"])
        self.assertEqual(self.result("audit", moved / "project.toml", "--no-snapshot", code=1)["state"]["verdicts"], {"contradicted": 1})

    def test_open_work_prevents_a_clean_label(self):
        found = self.freeze()
        self.assertEqual(self.reasons(found), {"findings that are not closed", "statements that are contradicted or in conflict",
                                               "pages that nobody reviewed"})
        report = self.result("baseline", "promote", self.config, "--approver", "reviewer", code=1)
        self.assertFalse(report["promoted"])
        self.assertEqual(self.reasons(report), self.reasons(found))

    def test_clean_promotion_needs_another_person(self):
        self.write("product/settings.toml", "[retention]\ndays = 30\n")
        self.cli("snapshot", self.config)
        store = self.store(readonly=False)
        with store.change("coverage", actor="tester") as change:
            change.save(r.Coverage(id="coverage:guide", rev=1, project="sample-help", source="source:help", path="guide.md", method="read", status="checked"))
        item = self.freeze("--actor", "author")["baseline"]
        self.cli("baseline", "promote", self.config, "--approver", "Author", code=2)
        report = self.result("baseline", "promote", self.config, "--approver", "reviewer", "--reason", "All pages read")
        self.assertEqual((report["baseline"]["label"], report["baseline"]["parent"], report["baseline"]["manifest"]),
                         ("clean", item["id"], item["manifest"]))
        self.assertTrue(self.verify(report["baseline"]["id"])["verified"])
        self.assertEqual([b["label"] for b in self.result("baseline", "list", self.config)["baselines"]], ["audit", "clean"])
        self.write("help/new.md", "Another page.\n")
        self.cli("audit", self.config)
        self.assertEqual(self.reasons(self.freeze()), {"pages that nobody reviewed"})

    def test_gaps_rules_and_unknowns_are_named(self):
        self.configure(source_toml("help"), source_toml("product", role="behavior", extra="max_file_bytes = 4"),
                       rules=rule_toml("r", "behavior", "all", ["product"], ["help"], True))
        self.cli("snapshot", self.config, code=3)
        found = self.freeze()
        self.assertLessEqual({"sources with gaps", "statements without a full decision", "evidence that could not be located"}, self.reasons(found))
        self.assertTrue(self.verify()["verified"])

    def test_no_baseline(self):
        self.cli("baseline", "verify", self.config, code=2)
        self.assertEqual(self.result("baseline", "list", self.config)["baselines"], [])


if __name__ == "__main__":
    unittest.main()
