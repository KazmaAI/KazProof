from __future__ import annotations

from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from kazproof.review import PageReview
from kazproof.sources.bundle import read_bundle


class ReviewTests(unittest.TestCase):
    def setUp(self):
        self.ledger = read_bundle(ROOT / "examples/retention").ledger
        self.prior = "archive.md#37a2b8a3fff2c65b"
        self.review = PageReview(self.ledger, "archive.md", {"archive.md": 2, "commands.txt": 1})

    def test_recheck_and_duplicate_preserve_locations(self):
        self.review.recheck(self.prior)
        self.review.add(1, "Run the export command.", ["commands.txt:1"])
        records = self.review.prepare()
        self.assertEqual(len(records), 1)
        self.assertEqual(records[0]["also_at"], [1])
        self.assertEqual(records[0]["evidence"], ["commands.txt:1"])
        self.assertNotIn("also_at", self.ledger.claims[self.prior])
        self.assertEqual(self.ledger.pages["archive.md"]["status"], "PARTIAL")

    def test_incomplete_review_and_invalid_lines(self):
        with self.assertRaisesRegex(ValueError, "prior"):
            self.review.prepare()
        for line, refs in [(0, ["commands.txt:1"]), (1, []), (2, ["commands.txt:2"])]:
            with self.assertRaises(ValueError):
                self.review.add(line, "New claim", refs)

    def test_proposal_requires_remediation_and_keeps_prior_verdict(self):
        with self.assertRaises(ValueError):
            self.review.add(1, "New claim", ["commands.txt:1"], verdict="FALSE")
        self.review.recheck(self.prior)
        self.review.add(1, "New claim", ["commands.txt:1"], verdict="FALSE",
                        severity="High", fix_in="product", topic="Behavior",
                        actual="No output", suggested_fix="Implement the documented export")
        with self.assertRaisesRegex(ValueError, "conflict"):
            self.review.add(2, "New claim", ["commands.txt:1"])
        self.assertEqual(self.review.prepare()[0]["fix_in"], "product")


if __name__ == "__main__":
    unittest.main()
