"""Findings of an earlier audit go on here: with new evidence, with the answer of a person, and when their statement is gone."""
from __future__ import annotations

from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests")]

from kazproof.domain import records as r
from support import archive
from test_import import ImportCase, ident

FIRST = ident("finding", "F-1")


class EarlierCase(ImportCase):
    """The first pass of the example, with another sentence in line 2 of the guide."""

    SAID = "`--days` defaults to 30 days."
    USAGE = "import argparse\nparser = argparse.ArgumentParser(prog='tool')\nparser.add_argument('--days', type=int, default={})\nargs = parser.parse_args()\n"

    def start(self, said: str = SAID, *, option: bool = True, change=lambda rows: rows) -> None:
        """`option` replaces the evidence of the archive by the option of a program, which a rule can compare."""
        self.write("help/guide.md", f"# Guide\n{said}\nRun the export command.\n")
        self.product(14)
        evidence = b'["product:settings.toml:2"]'
        rows = change({k: v.replace(b"Retention is 30 days.", said.encode()).replace(evidence, b"[]" if option else evidence) for k, v in archive.build().items() if k.startswith("pass-1/")})
        data = archive.manifest(rows)
        self.cli("import", self.config, archive.write_folder(self.base / "first", archive.build(rows, passes=[{**data["passes"][0], "declared": {}}])))
        self.cli("snapshot", self.config)
        if option:
            self.link("C-1")
        self.cli("audit", self.config, code=None)

    def link(self, claim: str) -> None:
        self.cli("review", "link", self.config, ident("claim", claim), "--question", "behavior", "--source", "product", "--option", "tool --days", "--reason", "Its program", "--actor", "sam")

    def product(self, days: int) -> None:
        self.write("product/tool.py", self.USAGE.format(days))

    def finding(self, name: str = "F-1") -> r.Finding:
        with self.store() as store:
            return store.get(ident("finding", name))

    def about(self, claim: str) -> list[r.Finding]:
        """Every finding about a statement of the archive."""
        with self.store() as store:
            return [f for f in store.heads("finding") if any(store.get(store.get(d).occurrence).claim.startswith(ident("claim", claim) + "@") for d in f.decisions)]

    def watch(self) -> None:
        self.cli("watch", self.config, code=None)
        self.assertEqual(self.result("workspace", "check", self.config)["problems"], [])


class ContinuationTests(EarlierCase):
    def test_new_evidence_goes_to_the_same_finding(self):
        self.start()
        (found,) = self.about("C-1")
        self.assertEqual((found.id, found.status, found.severity, found.title, found.owner), (FIRST, "open", "High", "Retention", "docs"))
        self.assertEqual(found.actual, "product: tool --days: the default of --days is 14 days, not 30 days. The earlier audit said: 14 days")
        with self.store() as store:
            (answered,) = [store.get(d) for d in found.decisions]
            self.assertEqual((answered.verdict, answered.method), ("contradicted", "structured"), "the finding names the new answer and not the old one")
        before = found.rev
        self.cli("watch", self.config, "--full", code=None)
        self.assertEqual(self.finding().rev, before, "nothing is new")
        self.product(7)
        self.watch()
        self.assertIn("is 7 days, not 30 days", self.finding().actual)

    def test_it_waits_for_a_check_once_the_statement_is_right(self):
        self.start()
        self.product(30)
        self.watch()
        self.assertEqual((self.finding().status, self.finding().reason), ("awaiting_verification", "The newest evidence no longer contradicts the statement."))
        self.product(60)
        self.watch()
        self.assertEqual((self.finding().status, self.finding().reason), ("open", "The evidence contradicts the statement again."))
        self.assertEqual(len(self.about("C-1")), 1)

    def test_a_verdict_that_is_only_carried_changes_nothing(self):
        self.start("Retention is 30 days.", option=False)
        found = self.finding()
        self.assertEqual((found.rev, found.status, found.actual, len(self.about("C-1"))), (1, "open", "14 days", 1))

    def test_compared_pages_in_the_same_audit(self):
        """Translations with differences are evaluated before, between and after the statements of the earlier audit."""
        with self.config.open("a", encoding="utf-8") as stream:
            stream.write('\n[[translations]]\nid = "more"\nsource = "help"\npages = [{ from = "more/{page}.md", to = "more/{page}.ar.md" }]\n')
        for n in range(6):
            self.write(f"help/more/page-{n}.md", f"# Export\n\nAn export has at most {n + 3} files.\n")
            self.write(f"help/more/page-{n}.ar.md", f"# التصدير\n\nيحتوي التصدير على {n + 20} ملفًا كحد أقصى.\n")
        self.start()
        with self.store() as store:
            pairs = [f for f in store.heads("finding") if f.type.startswith("translation")]
        self.assertEqual({f.status for f in pairs}, {"open"})
        self.product(30)
        self.watch()
        self.assertEqual(self.finding().status, "awaiting_verification")
        self.cli("audit", self.config, code=None)
        self.assertEqual(self.finding().status, "awaiting_verification")

    def test_both_places_have_to_be_right(self):
        """The Arabic statement stands in two lines. Only one of them is deleted at first."""
        self.write("help/guide.ar.md", "# الدليل\nمدة الاحتفاظ ٣٠ يومًا.\n\n\n\n\n\n\nمدة الاحتفاظ ٣٠ يومًا.\n")
        self.start()
        self.write("help/guide.ar.md", "# الدليل\n\n\n\n\n\n\n\nمدة الاحتفاظ ٣٠ يومًا.\n")
        self.watch()
        self.assertEqual(self.finding("F-2").status, "open")
        self.write("help/guide.ar.md", "# الدليل\n")
        self.watch()
        self.assertEqual((self.finding("F-2").status, self.finding("F-2").reason), ("awaiting_verification", "the statement is no longer in guide.ar.md"))

    def test_an_answer_about_one_of_two_places(self):
        self.write("help/guide.ar.md", "# الدليل\nمدة الاحتفاظ ٣٠ يومًا.\n\n\n\n\n\n\nمدة الاحتفاظ ٣٠ يومًا.\n")
        self.start()
        self.link("C-2")
        self.watch()
        self.assertEqual(self.finding("F-2").status, "open")
        with self.store() as store:
            places = [store.get(d).occurrence.partition("@")[0] for d in self.finding("F-2").decisions]
        self.assertEqual(len(set(places)), 2)
        for place, status in zip(places, ("open", "awaiting_verification")):
            self.cli("review", "decide", self.config, place, "--verdict", "supported", "--reason", "Another plan", "--actor", "sam")
            self.assertEqual(self.finding("F-2").status, status)

    def test_the_answer_of_a_person(self):
        self.start("Retention is 30 days.", option=False)
        self.cli("review", "decide", self.config, ident("claim", "C-1"), "--verdict", "supported", "--reason", "The plan has 30", "--actor", "sam")
        self.assertEqual(self.finding().status, "awaiting_verification")
        self.cli("review", "decide", self.config, ident("claim", "C-1"), "--verdict", "contradicted", "--reason", "It has 14 after all", "--actor", "sam")
        self.assertEqual((self.finding().status, self.finding().actual), ("open", "It has 14 after all The earlier audit said: 14 days"))
        self.assertEqual(len(self.about("C-1")), 1)

    def test_an_exception_lasts_until_the_evidence_changes(self):
        self.start(option=False)
        self.cli("review", "triage", self.config, FIRST, "--status", "accepted", "--until", "2028-01-01T00:00:00Z", "--reason", "Known", "--actor", "sam")
        self.link("C-1")
        self.watch()
        self.assertEqual((self.finding().status, len(self.about("C-1"))), ("accepted", 1))
        self.assertIn("is 14 days", self.finding().actual, "the new evidence says the same, so nothing opens")
        self.product(7)
        self.watch()
        self.assertEqual(self.finding().status, "open")


class EndedTests(EarlierCase):
    """What the earlier audit itself settled."""

    @staticmethod
    def withdrawn(rows: dict[str, bytes]) -> dict[str, bytes]:
        return {**rows, "pass-1/withdrawn.jsonl": archive.jsonl([{"id": "F-1", "reason": "Another product"}])}

    def begin(self, *, option: bool) -> None:
        original = archive.manifest

        def with_withdrawals(files: dict[str, bytes], **changes) -> dict:
            data = original(files, **changes)
            data["passes"][0]["members"]["withdrawals"] = "pass-1/withdrawn.jsonl"
            return data
        archive.manifest = with_withdrawals
        self.addCleanup(setattr, archive, "manifest", original)
        self.start(self.SAID if option else "Retention is 30 days.", option=option, change=self.withdrawn)

    def test_a_withdrawn_finding_does_not_return_by_itself(self):
        self.begin(option=False)
        self.assertEqual([(f.id, f.status) for f in self.about("C-1")], [(FIRST, "withdrawn")])

    def test_evidence_found_here_opens_a_finding_of_its_own(self):
        self.begin(option=True)
        self.assertEqual(sorted((f.status, f.id == FIRST) for f in self.about("C-1")), [("open", False), ("withdrawn", True)])

    def test_a_wrong_statement_without_a_finding(self):
        """The archive says that it is wrong and lists nothing. It would be missing from every group."""
        self.start("Retention is 30 days.", option=False, change=lambda rows: {**rows, "pass-1/findings.jsonl": b"\n".join(x for x in rows["pass-1/findings.jsonl"].splitlines() if b'"F-1"' not in x) + b"\n"})
        (found,) = self.about("C-1")
        self.assertEqual((found.status, found.severity, found.title), ("open", "High", "Retention is 30 days."))


if __name__ == "__main__":
    unittest.main()
