"""Which answers count now and which statements still wait, read from the history of a workspace."""
from __future__ import annotations

from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests")]

from kazproof.domain import records as r
from kazproof.evidence.links import WITHDRAWN, decisions, unclassified
from kazproof.storage.store import Store
from support.records import PROJECT, Clock, claim, occurrence, source


def decision(name: str, place: str, rev: int = 1, **changes) -> r.Decision:
    base = dict(id=f"decision:{name}", rev=rev, project=PROJECT, occurrence=f"occ:{place}@1", question="behavior", verdict="insufficient", reason="Nobody looked.", policy="behavior@1", method="review", actor="mona",
                decided_at="2027-07-01T00:00:00Z")
    return r.Decision(**{**base, **changes})


class LinkTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.store = Store.create(Path(folder.name) / "state", PROJECT, actor="tester", clock=Clock())
        self.addCleanup(self.store.close)
        self.save(source("help"), claim("known"), claim("new", disposition="unclassified"), *(occurrence(x, claim=f"claim:{c}@1", path=f"{x}.md") for x, c in (("a", "known"), ("b", "known"), ("c", "new"), ("d", "new"))))

    def save(self, *records: r.Record) -> None:
        with self.store.change("test", actor="tester") as change:
            for record in records:
                change.save(record)

    def counted(self) -> list[str]:
        return [d.id for d in decisions(self.store)]

    def test_a_newer_answer_replaces_the_older_one(self):
        self.save(decision("old", "a", basis="imported"))
        self.assertEqual(self.counted(), ["decision:old"])
        self.save(decision("new", "a", supersedes="decision:old@1"))
        self.assertEqual(self.counted(), ["decision:new"])

    def test_an_answer_does_not_replace_itself(self):
        self.save(decision("one", "a"))
        self.save(decision("one", "a", rev=2, reason="Somebody looked again.", supersedes="decision:one@1"))
        self.assertEqual(self.counted(), ["decision:one"])

    def test_answers_about_removed_statements_neither_count_nor_replace(self):
        self.save(decision("first", "a"))
        self.save(decision("second", "b", supersedes="decision:first@1"))
        self.assertEqual(self.counted(), ["decision:second"])
        self.save(occurrence("b", claim="claim:known@1", path="b.md", state="removed"))
        self.assertEqual(self.counted(), ["decision:first"])

    def test_a_withdrawn_answer_counts_no_longer_and_still_replaces(self):
        self.save(decision("old", "a"))
        self.save(decision("new", "a", supersedes="decision:old@1", method=WITHDRAWN))
        self.assertEqual(self.counted(), [])

    def test_statements_that_nobody_classified(self):
        self.assertEqual(unclassified(self.store, set()), [("claim:new", "occ:c"), ("claim:new", "occ:d")])
        self.assertEqual(unclassified(self.store, {"occ:c"}), [("claim:new", "occ:d")])
        self.save(occurrence("d", claim="claim:new@1", path="d.md", state="removed"))
        self.assertEqual(unclassified(self.store, {"occ:c"}), [])
        self.save(claim("new", disposition="narrative"))
        self.assertEqual(unclassified(self.store, set()), [])


if __name__ == "__main__":
    unittest.main()
