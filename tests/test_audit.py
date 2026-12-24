"""Portable invariants from the audit tool, with fictional data only."""
from __future__ import annotations

from copy import deepcopy
import json
from pathlib import Path
import shutil
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from kazproof.app import focus, summary
from kazproof.compare.pages import compare
from kazproof.domain.ledger import claim_id
from kazproof.observe.impact import Hunk, impact
from kazproof.sources.bundle import read_bundle

DEMO = ROOT / "examples/retention"
EN = "guide.md#2e5bb8321b5fc23e"
AR = "guide.ar.md#f0630f55d9ef377b"


class AuditTests(unittest.TestCase):
    def setUp(self):
        self.bundle = read_bundle(DEMO)
        self.ledger = self.bundle.ledger

    def test_original_claim_ids(self):
        self.assertEqual(claim_id("p", " Ａ\tb "), "p#c8687a08aa5d6ed2")
        self.assertEqual(claim_id("guide.ar.md", "مدة الاحتفاظ ٣٠ يومًا."), AR)
        self.assertNotEqual(claim_id("p", "test"), claim_id("q", "test"))

    def test_ownership_withdrawal_and_reuse(self):
        self.assertEqual(summary(self.bundle)["fix_in"], {"docs": 2})
        self.assertEqual(self.ledger.groups(), {"G-63152b1759122d4b": sorted([EN, AR])})
        self.assertEqual(len(focus(self.bundle, "guide.md")["withdrawals"]), 1)
        for key, value in [("fix_in", "unknown"), ("severity", "Critical"), ("withdrawn", True)]:
            with self.subTest(key=key):
                ledger = deepcopy(self.ledger)
                ledger.findings[EN][key] = value
                with self.assertRaises(ValueError):
                    ledger.validate()
        self.ledger.pages["guide.md"]["status"] = "PARTIAL"
        with self.assertRaisesRegex(ValueError, "reuse"):
            self.ledger.validate()

    def test_reuse_must_end_at_a_judged_claim(self):
        first, second = [i for i, c in self.ledger.claims.items() if c["verdict"] == self.ledger.claims[EN]["verdict"]][:2]
        ledger = deepcopy(self.ledger)
        for page in ledger.pages.values():
            page["status"] = "CHECKED"
        for name, other in ((first, second), (second, first)):
            ledger.claims[name].pop("english_claim_id", None)
            ledger.claims[name]["repo_claim_id"] = other
        with self.assertRaisesRegex(ValueError, "circular"):
            ledger.validate()
        del ledger.claims[first]["repo_claim_id"]
        ledger.validate()

    def test_broken_evidence_and_ledger(self):
        self.ledger.claims[EN]["evidence"] = ["file:0"]
        with self.assertRaisesRegex(ValueError, "reference"):
            self.ledger.validate()
        self.ledger.claims[EN]["evidence"] = ["file:1"]
        del self.ledger.findings[EN]
        with self.assertRaisesRegex(ValueError, "IDs differ"):
            self.ledger.validate()

    def test_noop_and_old_side_insertion(self):
        self.assertFalse(impact(self.bundle, [], [])["pages"])
        for n, expected in [(0, []), (1, [EN]), (2, [EN]), (3, [])]:
            result = impact(self.bundle, [], [Hunk("settings.toml", n, 0)])
            self.assertEqual(result["citation"], expected)
            self.assertEqual(len(result["related"]), 3)

    def test_index_and_cycles(self):
        self.bundle.links = {"header": ["template"], "template": ["header", "guide.md"]}
        self.bundle.evidence = {"defaults": [EN]}
        report = impact(self.bundle, ["header", "new-option", "defaults"], [])
        self.assertEqual(report["unmapped"], ["new-option"])
        self.assertIn(AR, report["related"])
        self.assertEqual(report["direct"], [EN])
        self.assertFalse(report["citation"])

    def test_namespaced_evidence_with_exact_location(self):
        self.bundle.evidence = {"product:settings.toml": [EN]}
        report = impact(self.bundle, [], [Hunk("product:settings.toml", 2, 1)])
        self.assertEqual(report["citation"], [EN])
        self.assertNotIn(AR, report["direct"])
        self.assertIn(AR, report["related"])

    def test_fact_hint_does_not_establish_direct_evidence(self):
        self.bundle.links.clear()
        self.bundle.facts = {"retention": {"occurrences": [EN]}}
        self.bundle.hints = [{"truth_id": "retention", "doc": "archive.md"}]
        report = impact(self.bundle, ["settings.toml"], [])
        self.assertEqual(report["facts"], ["retention"])
        self.assertIn("archive.md#37a2b8a3fff2c65b", report["related"])

    def test_locale_numbers_keep_multiplicity(self):
        result = compare("30% and 30% cost 1.5", "السعر ١٫٥ والنسبة ٣٠٪")
        self.assertEqual(result["left_only"], {"30%": 1})
        self.assertFalse(result["right_only"])
        self.assertEqual(compare("۱۴", "14")["right_only"], {})

    def test_digest_and_revision_checks(self):
        with tempfile.TemporaryDirectory() as td:
            folder = Path(td) / "data"
            shutil.copytree(DEMO, folder)
            meta = folder / "manifest.json"
            content = json.loads(meta.read_text(encoding="utf-8"))
            content["release_sha"] = "a-revision"
            meta.write_text(json.dumps(content), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "revision"):
                read_bundle(folder)
            meta.unlink()
            self.assertEqual(read_bundle(folder).manifest, "absent")
            (folder / "evidence.json").write_text('{"p":["missing"]}', encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "absent claim"):
                read_bundle(folder)

    def test_missing_support_does_not_pass_gate(self):
        self.ledger.pages["archive.md"]["status"] = "CHECKED"
        for key, finding in self.ledger.findings.items():
            self.ledger.withdrawn[key] = {"id": key, "reason": "Reviewed"}
        self.assertEqual(summary(self.bundle)["gate"], "READY FOR INDEPENDENT REVIEW")
        row = self.ledger.claims["guide.md#37a2b8a3fff2c65b"]
        row["evidence"] = []
        row["evidence_files"] = []
        self.assertEqual(summary(self.bundle)["gate"], "PROVISIONAL")

    def test_declared_counts_are_checked(self):
        page = self.ledger.pages["guide.md"]
        page.update(claims="3", findings="1")
        self.ledger.validate()
        page["findings"] = "2"
        with self.assertRaisesRegex(ValueError, "coverage count"):
            self.ledger.validate()

    def test_consistent_pins_without_manifest(self):
        with tempfile.TemporaryDirectory() as td:
            folder = Path(td) / "data"
            shutil.copytree(DEMO, folder)
            (folder / "manifest.json").unlink()
            ledger = folder / "claims.jsonl"
            rows = [json.loads(line) for line in ledger.read_text(encoding="utf-8").splitlines()]
            for index, row in enumerate(rows):
                row["release_sha"] = "v1" if index else "v2"
            ledger.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "revision"):
                read_bundle(folder)


if __name__ == "__main__":
    unittest.main()
