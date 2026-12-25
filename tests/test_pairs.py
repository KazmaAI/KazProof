"""Pairs of sentences with the answer that a person gives. A wrong answer is one that misleads: a contradiction that is called agreement, or an agreement that is called a contradiction."""
from __future__ import annotations

from collections import Counter
from pathlib import Path
import re
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests")]

from kazproof.compare.documents import match
from test_compare_documents import NOW, page

MISLEADING = {"contradicts": {"agrees", "same"}, "partly": {"agrees", "same", "conflict"}, "agrees": {"conflict"}, "other": {"agrees", "same", "conflict"}}
EXACT = {"contradicts": {"conflict"}, "partly": {"qualifier", "unclear"}, "agrees": {"agrees", "same"}, "other": {"nothing", "similar"}}


def judged(name: str) -> tuple[Counter, list[str]]:
    """How many answers are exact, vague and misleading, and the misleading ones."""
    counts, wrong = Counter(), []
    for line in (ROOT / "tests" / "fixtures" / name).read_text(encoding="utf-8").splitlines():
        if not line.strip() or line.startswith("#"):
            continue
        expected, governing, other = (x.strip() for x in line.split("|"))
        tags = ["ar" if re.search("[\u0600-\u06ff]", x) else "en" for x in (governing, other)]
        relations = [x for x in match(page(governing, tag=tags[0]), page(other, source="help", tag=tags[1]), NOW).relations if x.other]
        kind = relations[0].kind if relations else "nothing"
        counts["misleading" if kind in MISLEADING[expected] else "exact" if kind in EXACT[expected] else "vague"] += 1
        if kind in MISLEADING[expected]:
            wrong.append(f"{expected}, but {kind}: {governing} | {other}")
    return counts, wrong


class PairTests(unittest.TestCase):
    """The first run on each set is recorded in evidence/S12.md."""

    def test_pairs_the_rules_were_written_for(self):
        counts, wrong = judged("pairs.txt")
        self.assertEqual(wrong, [])
        self.assertEqual(counts, {"exact": 136, "vague": 8})

    def test_pairs_written_before_the_rules(self):
        counts, wrong = judged("pairs-unseen.txt")
        self.assertEqual(wrong, [])
        self.assertEqual(counts, {"exact": 66, "vague": 8})


if __name__ == "__main__":
    unittest.main()
