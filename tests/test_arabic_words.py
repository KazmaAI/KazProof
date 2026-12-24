"""Values and fixed sentences of the program in Arabic, with the forms that Arabic has for one, two, a few and many."""
from __future__ import annotations

from decimal import Decimal
from pathlib import Path
import re
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests")]

from kazproof.compare.values import _SIGN, show
from kazproof.report.arabic import sentence, value
from kazproof.report.texts import ARABIC_TWO, ARABIC_UNITS, Words
from kazproof.report.view import Value
from kazproof.review.causes import _RULED


def bare(text: str | None) -> str | None:
    """Without the signs that keep a piece in its own direction."""
    return text and re.sub("[\u2066\u2068\u2069]", "", text)


class ValueTests(unittest.TestCase):
    def test_one_two_a_few_and_many(self):
        for english, arabic in (("1 day", "يوم واحد"), ("at most 1 hour", "ساعة واحدة كحد أقصى"), ("at most 2 days", "يومان كحد أقصى"), ("more than 2 days", "أكثر من يومين"), ("3 days", "3 أيام"), ("at least 10 days", "10 أيام كحد أدنى"),
                                ("11 days", "11 يومًا"), ("99 days", "99 يومًا"), ("100 days", "100 يوم"), ("103 days", "103 أيام"), ("2 business days", "يوما عمل"), ("30 to 40 days", "من 30 إلى 40 يومًا"), ("Friday and Sunday", "الجمعة والأحد")):
            self.assertEqual(value(english), arabic, english)

    def test_every_sign_and_every_unit_that_the_reports_know(self):
        for unit in ARABIC_UNITS:
            for sign in _SIGN.values():
                self.assertRegex(value(sign + show(Decimal(7), unit)) or "", "[\u0600-\u06ff°]", unit)
        self.assertLessEqual(set(ARABIC_TWO), set(ARABIC_UNITS))

    def test_the_reports_count_in_the_same_way(self):
        item = Value("number", "2", "day", "le")
        self.assertEqual("".join(str(getattr(x, "text", x)) for x in Words("ar").value(item)), "يومان كحد أقصى")
        self.assertEqual("".join(str(getattr(x, "text", x)) for x in Words("en").value(item)), "at most 2 days")

    def test_words_that_nobody_knows_stay_english(self):
        for text in ("3 widgets", "at most 3 widgets", "Friday and parcels", "see below", "", "The passage “A” says 3 widgets, the Arabic version says 4 widgets"):
            self.assertIsNone(sentence(text), text)


class SentenceTests(unittest.TestCase):
    def test_what_a_document_says_stays_as_it_is(self):
        self.assertEqual(bare(sentence("The passage “Refunds take 2 days” says at most 2 days, the Arabic version says at most 8 days")), "في الأصل «Refunds take 2 days»: يومان كحد أقصى. وفي النسخة العربية: 8 أيام كحد أقصى")
        self.assertEqual(bare(sentence("“Keep {it}” differs in value: 30 days instead of at most 14 days")), "تختلف هذه العبارة عن «Keep {it}» في القيمة: 30 يومًا بدل 14 يومًا كحد أقصى")
        self.assertEqual(bare(sentence("help/a.md:3: “Keep it” differs in value: 30 days instead of at most 14 days.")), "help/a.md:3: «Keep it». تختلف عنها هذه العبارة في القيمة: 30 يومًا بدل 14 يومًا كحد أقصى.")

    def test_a_remedy_can_quote_the_statement_that_decides(self):
        self.assertEqual(bare(sentence("State “Refunds take 8 days.” in every place, or show why the statement is right.")), "اذكر «Refunds take 8 days.» في كل المواضع، أو بيّن لماذا العبارة هنا صحيحة.")

    def test_every_fixed_remedy_has_words(self):
        for text in _RULED.pattern.replace("\\.", ".").replace(".+", "at most 14 days").split("|"):
            self.assertRegex(sentence(text) or "", "[\u0600-\u06ff]", text)


if __name__ == "__main__":
    unittest.main()
