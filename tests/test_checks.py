"""What a model says is compared with the passages that it was shown, and with what rules know. No check can make an answer better."""
from __future__ import annotations

from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests")]

from kazproof.assist import checks
from kazproof.assist.tasks import Passage
from kazproof.domain import records as r

CODE = Passage("symbol", 'def rows(items):\n    """Newest first."""\n    return sorted(items, reverse=True)', ref="evidence:rows@1")
SETTING = Passage("key", "idle_seconds = 1800", ref="evidence:idle@1")


def claim(text: str, *, language: str = "en", **more) -> r.Claim:
    return r.Claim(id="claim:x", rev=1, project="project:x", text=text, language=language, **more)


def cite(passage: str, quote: str) -> dict[str, str]:
    return {"passage": passage, "quote": quote}


class CitationTests(unittest.TestCase):
    def statuses(self, *citations, passages=(CODE, SETTING)) -> list[str]:
        return [c.status for c in checks.cited(citations, passages)]

    def test_words_that_stand_there(self):
        found = checks.cited([cite("E1", "return sorted(items, reverse=True)"), cite("E2", "1800")], (CODE, SETTING))
        self.assertEqual([(c.status, c.evidence) for c in found], [("verbatim", "evidence:rows@1"), ("verbatim", "evidence:idle@1")])
        self.assertEqual(self.statuses(cite("E1", 'def rows(items): """Newest first."""')), ["verbatim"])  # Only space differs.
        self.assertEqual(self.statuses(cite("E1", "ثلاثون دقيقة"), passages=(Passage("quote", "تنتهي الجلسة بعد ثلاثون دقيقة."),)), ["verbatim"])

    def test_words_that_do_not(self):
        for quote in ("return sorted(items)", "Return sorted(items, reverse=True)", "oldest first", "ewest first", "Newest firs", "return sorted(items, reverse=False)", "", " ", "...", '"""'):
            with self.subTest(quote):
                self.assertEqual(self.statuses(cite("E1", quote)), ["altered"])
        self.assertEqual(self.statuses(cite("E2", "180")), ["altered"])  # A part of a number is another number.
        self.assertEqual(self.statuses(cite("E2", "Newest first")), ["altered"])  # It stands in the other passage.

    def test_a_part_of_a_number_is_another_number(self):
        for text, cut, whole in (("It stops after 1,500 rows.", ("after 1", "500 rows", "500"), ("1,500", "after 1,500")), ("It takes 2.5 s", ("2", "5 s", "takes 2"), ("2.5", "takes 2.5 s")), ("offset = -5", ("5",), ("-5", "offset = -5")),
                                 ("-5 is the lowest", ("5 is",), ("-5 is",)), ("المدة ١٫٥ ساعة", ("١", "٥ ساعة"), ("١٫٥ ساعة",)), ("It has 1’000 rows", ("000 rows",), ("1’000",)),
                                 ("It has 1\u202f500 rows", ("500 rows", "has 1"), ("1\u202f500", "1 500 rows")), ("In 2027 500 people came", (), ("500 people", "In 2027")),
                                 ("After 30. 5 more follow, 3-5 rows, (7) or 8.", (), ("30", "After 30", "5 more", "5 rows", "7", "8", "5 rows, (7) or 8")), ("2027-08-31", (), ("08-31", "2027"))):
            for quotes, status in ((cut, "altered"), (whole, "verbatim")):
                for quote in quotes:
                    with self.subTest(text=text, quote=quote):
                        self.assertEqual(self.statuses(cite("E1", quote), passages=(Passage("quote", text),)), [status])

    def test_passages_that_were_never_shown(self):
        for name in ("E3", "E0", "e1", "1", "", " ", "\n", "export.py"):
            with self.subTest(name):
                self.assertEqual(self.statuses(cite(name, "Newest first")), ["unknown"])

    def test_one_wrong_citation_spoils_the_answer(self):
        """A model that invents one quotation may have invented the rest of its reason as well."""
        good, bad, strange = cite("E1", "Newest first"), cite("E1", "Oldest first"), cite("E9", "Newest first")
        for citations, told in (((good, bad), "“Oldest first”"), ((strange, good), "E9, which it was not shown"), ((), "cites nothing")):
            with self.subTest(told):
                self.assertIn(told, checks.unusable("contradicted", checks.cited(citations, (CODE,))))
        self.assertEqual(checks.unusable("contradicted", checks.cited((good,), (CODE,))), "")

    def test_what_every_verdict_needs(self):
        one, two = checks.cited((cite("E1", "Newest first"),), (CODE, SETTING)), checks.cited((cite("E1", "Newest first"), cite("E2", "1800")), (CODE, SETTING))
        twice = checks.cited((cite("E1", "Newest first"), cite("E1", "return")), (CODE, SETTING))
        for verdict, found, fine in (("supported", (), False), ("partial", (), False), ("contradicted", (), False), ("conflict", (), False), ("insufficient", (), True), ("unclear", (), True),
                                     ("supported", one, True), ("partial", one, True), ("contradicted", one, True), ("conflict", one, False), ("conflict", twice, False), ("conflict", two, True), ("insufficient", one, True)):
            with self.subTest(verdict=verdict, citations=len(found)):
                self.assertEqual(checks.unusable(verdict, found) == "", fine)
        self.assertNotEqual(checks.unusable("insufficient", checks.cited((cite("E1", "made up"),), (CODE,))), "")


class DisputeTests(unittest.TestCase):
    def against(self, verdict: str, text: str, passages=(CODE,), quotes=(("E1", "Newest first"),), **more) -> list[str]:
        language = more.pop("language", "en")
        return list(checks.against(verdict, claim(text, language=language), passages, checks.cited([cite(*q) for q in quotes], passages), **more))

    def test_numbers_have_to_stand_in_a_cited_passage(self):
        minutes = "A session ends after 30 minutes."
        self.assertEqual(self.against("supported", minutes, (SETTING,), (("E1", "1800"),)), [])  # The same time in seconds, where the code names no unit.
        self.assertEqual(self.against("supported", minutes, (Passage("quote", "Sessions last half an hour or 1,800 seconds."),), (("E1", "half an hour"),)), [])
        for text in ("idle_seconds = 3600", "Sessions end after 30 hours.", "Sessions end.", "Sessions keep 1800 rows."):
            with self.subTest(text):
                self.assertEqual(self.against("supported", minutes, (Passage("key", text),), (("E1", text.split()[0]),)), ["The statement says 30 minutes, and no cited passage does."])
        self.assertEqual(self.against("supported", minutes, (CODE, SETTING)), ["The statement says 30 minutes, and no cited passage does."])  # The right passage was shown, but not cited.
        self.assertEqual(self.against("contradicted", minutes), [])
        self.assertEqual(self.against("supported", "تنتهي الجلسة بعد ٣٠ دقيقة.", (SETTING,), (("E1", "1800"),), language="ar"), [])
        self.assertEqual(len(self.against("supported", "تنتهي الجلسة بعد ٤٠ دقيقة.", (SETTING,), (("E1", "1800"),), language="ar")), 1)

    def test_versions_and_days(self):
        for text, told, same, other in (("It works since version 2.1.", "2.1", "New in version 2.1", "New in version 2.2"), ("It ends on 2027-03-01.", "2027-03-01", "until: 2027-03-01", "until: 2027-03-02")):
            with self.subTest(text):
                self.assertEqual(self.against("supported", text, (Passage("quote", same),), (("E1", same.split()[0].strip(":")),)), [])
                self.assertEqual(self.against("supported", text, (Passage("quote", other),), (("E1", other.split()[0].strip(":")),)), [f"The statement says {told}, and no cited passage does."])

    def test_rules_that_found_a_difference(self):
        self.assertEqual(self.against("supported", "It sorts.", differs=("the conditions differ",)), ["By rule there is a difference: the conditions differ"])
        self.assertEqual(self.against("contradicted", "It sorts.", differs=("the conditions differ",)), [])

    def test_what_a_person_decided_before(self):
        self.assertEqual(self.against("supported", "It sorts.", earlier=("sam", "contradicted")), ["sam decided contradicted on the former evidence."])
        self.assertEqual(self.against("supported", "It sorts.", earlier=("sam", "supported")), [])

    def test_a_passage_that_was_cut(self):
        self.assertEqual(self.against("supported", "It sorts.", (CODE, Passage("file", "x", False))), ["Only the first part of E2 was shown."])

    def test_sentences_that_promise_something_are_no_decoration(self):
        for text, more, told in (("Exports must be signed.", {"modality": "must"}, "must"), ("It never expires.", {"polarity": "negative"}, "denies"), ("Join 40 teams today.", {}, "40")):
            with self.subTest(text):
                for kind in ("narrative", "example"):
                    self.assertIn(told, " ".join(checks.doubts(kind, claim(text, **more))))
                for kind in ("checkable", "procedure"):
                    self.assertEqual(checks.doubts(kind, claim(text, **more)), ())
        self.assertEqual(checks.doubts("narrative", claim("Welcome to the guide.")), ())


if __name__ == "__main__":
    unittest.main()
