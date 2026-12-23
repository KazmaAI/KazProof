"""Parsers keep exact positions and refuse syntax they cannot interpret."""
from __future__ import annotations

from decimal import Decimal
import json
from pathlib import Path
import sys
import tomllib
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests")]

from kazproof.extract.documents import read
from kazproof.extract.languages import Language, language, register, supported
from kazproof.extract.python import Module
from kazproof.extract.quantities import facts, numerals
from kazproof.extract.structured import Malformed, lookup, parse
from kazproof.extract.text import Text
from kazproof.extract.xml import parse_xml

JSON = '{"plans": [{"id": "basic", "days": 14, "rate": 0.10}, {"id": "pro", "days": 30}], "a.b": {"c": null}, "ar": "مدة"}'
TOML = '''title = "x"
[retention]
days = 14 # comment ] "
note = """two
days = 99"""
[[plans]]
id = "basic"
limits = { files = 5, sizes = [1,
  2] }
[[plans]]
id = "pro"
limits.files = 50
'''
YAML = '''# settings
retention:
  days: 14   # default
  note: "a: b # c"
plans:
- id: basic
  tags: [a, 'b c', 3]
- id: pro
  limits: {files: 50, open: true}
text: |
  line one
    indented

  last
folded: >-
  joined
  words
empty:
url: http://example.test/x#y
'''


class StructuredTests(unittest.TestCase):
    def check(self, text: str, kind: str, key: str, value: object, shown: str) -> None:
        nodes = lookup(parse(text, kind), key)
        self.assertEqual([n.plain() for n in nodes], [value], key)
        self.assertEqual(text[nodes[0].start:nodes[0].end], shown)

    def test_values_match_the_standard_parsers(self):
        self.assertEqual(parse(JSON, "application/json").plain(), json.loads(JSON, parse_float=Decimal))
        self.assertEqual(parse(TOML, "application/toml").plain(), tomllib.loads(TOML))
        crlf = TOML.replace("\n", "\r\n")
        node = lookup(parse(crlf, "application/toml"), "plans[id=pro].limits.files")[0]
        self.assertEqual(crlf[node.start:node.end], "limits.files = 50")

    def test_yaml_matches_an_independent_parser(self):
        try:
            import yaml
        except ImportError:
            self.skipTest("PyYAML is not installed")
        self.assertEqual(parse(YAML, "application/yaml").plain(), yaml.safe_load(YAML))
        self.assertEqual(parse("- a\n-\n  - b\n  - c: 1\n    d: 2\n", "application/yaml").plain(), yaml.safe_load("- a\n-\n  - b\n  - c: 1\n    d: 2\n"))

    def test_keys_select_one_exact_range(self):
        self.check(JSON, "application/json", "plans[id=basic].days", 14, '"days": 14')
        self.check(JSON, "application/json", "plans[1].days", 30, '"days": 30')
        self.check(JSON, "application/json", '"a.b".c', None, '"c": null')
        self.check(JSON, "application/json", "a.b.c", None, '"c": null')
        self.check(TOML, "application/toml", "retention.days", 14, "days = 14")
        self.check(TOML, "application/toml", "plans[id=basic].id", "basic", 'id = "basic"')
        self.check(YAML, "application/yaml", "retention.days", 14, "days: 14")
        self.check(YAML, "application/yaml", "plans[id=pro].limits.files", 50, "files: 50")
        self.check("[main]\ndays = 14\n", "text/x-ini", "main.days", "14", "days = 14")
        self.check("A.B=1 # x\nexport C='2'\n", "text/x-env", "A.B", "1", "A.B=1 # x")
        self.check('plan,price\nbasic,"5,00"\n', "text/csv", "[plan=basic].price", "5,00", '"5,00"')
        self.assertEqual(lookup(parse(JSON, "application/json"), "plans[id=none].days"), [])

    def test_unsupported_or_broken_input_is_refused(self):
        for kind, text in [("application/json", '{"a": 1, "a": 2}'), ("application/json", "[1,]"), ("application/json", "[" * 100),
                           ("application/yaml", "a: &x 1\nb: *x\n"), ("application/yaml", "a: !!python/object x\n"), ("application/yaml", "a: 1\na: 2\n"),
                           ("application/yaml", "a: one\n  two\n"), ("application/yaml", "a:\n\tb: 1\n"), ("application/yaml", "a: 1\n---\nb: 2\n"),
                           ("application/toml", "a = "), ("text/csv", "a,b\n1\n"), ("text/csv", "a,a\n1,2\n"), ("text/x-ini", "novalue\n")]:
            with self.subTest(text=text), self.assertRaises(Malformed):
                parse(text, kind)
        for body in (b'<!DOCTYPE x [<!ENTITY a "b">]><x>&a;</x>', b"<a><b></a>", b""):
            with self.assertRaises(Malformed):
                parse_xml(body)


class PythonTests(unittest.TestCase):
    CODE = '''"""Module."""
DAYS = 14  # default
RATE: float = 0.5

def keep(days=DAYS, *, plan="basic"):
    """Keep records."""
    # why
    return days

class Store:
    SIZE = -3

    @property
    def limit(self):
        return self.SIZE
'''

    def digest(self, code: str, name: str) -> str:
        return Module(Text(code.encode())).find(name)[0].digest

    def test_definitions_values_and_positions(self):
        module = Module(Text(self.CODE.encode()))
        found = {s.name: s for s in module.symbols}
        self.assertEqual({k: s.observed for k, s in found.items() if s.form == "value"}, {"DAYS": 14, "RATE": Decimal("0.5"), "Store.SIZE": -3})
        self.assertEqual(found["keep"].observed, {"signature": "keep(days=DAYS, *, plan='basic')".replace("'", '"')})
        self.assertTrue(self.CODE[found["Store.limit"].start:].startswith("@property"))
        self.assertTrue(self.CODE[:found["keep"].end].endswith("return days"))

    def test_only_code_changes_the_digest(self):
        for quiet in (self.CODE.replace("# why", "# other reason"), self.CODE.replace("Keep records.", "Keep the records."), "\n\n" + self.CODE):
            self.assertEqual(self.digest(self.CODE, "keep"), self.digest(quiet, "keep"))
        self.assertNotEqual(self.digest(self.CODE, "keep"), self.digest(self.CODE.replace("return days", "return days + 1"), "keep"))
        text = "é = 1; ZED = '# no comment'\n"
        self.assertEqual([s.observed for s in Module(Text(text.encode())).find("ZED")], ["# no comment"])

    def test_conditional_definitions_are_all_reported(self):
        module = Module(Text(b"import os\nif os.name == 'nt':\n    DAYS = 1\nelse:\n    DAYS = 2\ntry:\n    X = f()\nexcept OSError:\n    X = None\n"))
        self.assertEqual([s.observed for s in module.find("DAYS")], [1, 2])
        self.assertEqual([s.observed for s in module.find("X")], [{"expression": "f()"}, None])
        with self.assertRaises(Malformed):
            Module(Text(b"def (:\n"))


class QuantityTests(unittest.TestCase):
    def read(self, text: str, tag: str = "en") -> list[tuple]:
        return [(str(f.value), f.unit, f.operator) for f in facts(text, tag)]

    def test_english(self):
        self.assertEqual(self.read("Kept for at least 30 days, up to $1,200.50 and 15%."), [("30", "day", "ge"), ("1200.50", "USD", "le"), ("15", "percent", "eq")])
        self.assertEqual(self.read("Keep thirty days or 1.5 million rows since July 1, 2027."),
                         [("30", "day", "eq"), ("1500000", "row", "eq"), ("2027-07-01", None, "eq")])
        span = facts("5–10 users", "en")[0]
        self.assertEqual((span.value, span.high, span.unit), (5, 10, "user"))
        self.assertTrue(facts("due 01/07/2027", "en")[0].ambiguous)
        self.assertFalse(facts("due 13/07/2027", "en")[0].ambiguous)
        self.assertEqual(self.read("one of them on its own"), [])

    def test_arabic(self):
        self.assertEqual(self.read("مدة الاحتفاظ ٣٠ يومًا، ولا تقل عن ١٬٥٠٠٫٥ ريال", "ar"), [("30", "day", "eq"), ("1500.5", "SAR", "ge")])
        self.assertEqual(self.read("خلال يومين منذ ١ يوليو ٢٠٢٧ بنسبة ١٥٪", "ar"), [("2", "day", "le"), ("2027-07-01", None, "eq"), ("15", "percent", "eq")])
        self.assertEqual(self.read("ثلاثون يوماً", "ar"), self.read("30 يوما", "ar"))

    def test_numbers_of_several_words(self):
        for tag, table in {
                "en": {"twenty five files": 25, "one hundred and twenty files": 120, "a hundred files": 100, "two thousand five hundred files": 2500, "three hundred twenty-five files": 325, "two million files": 2000000, "one and two files": 2},
                "ar": {"ثلاثة عشر ملفًا": 13, "خمسة وعشرون ملفًا": 25, "أحد عشر ملفًا": 11, "اثني عشر ملفًا": 12, "مئة ملف": 100, "مائة وخمسة وعشرين ملفًا": 125, "ثلاثمئة ملف": 300, "ألف ومئتا ملف": 1200, "خمسون ألف ملف": 50000,
                       "خمسة وعشرة ملفات": 10, "يوم الأحد عشر ملفات": 10}}.items():
            for text, value in table.items():
                with self.subTest(text):
                    self.assertEqual(self.read(text, tag), [(str(value), "file", "eq")])
        self.assertEqual(self.read("two and a half hours"), [("2.5", "hour", "eq")])
        self.assertEqual(self.read("ساعتين ونصف", "ar"), [("2.5", "hour", "eq")])
        self.assertEqual((numerals("باثنتي عشرة لغة", "ar"), numerals("twelve languages", "en")), ({12}, {12}))

    def test_what_an_amount_is_for(self):
        for tag, table in {
                "en": {"100 requests per minute": ["minute"], "$5 per user per month": ["month", "user"], "$5/month": ["month"], "$5 monthly": ["month"], "3 times a week": ["week"], "10 GB for every project": ["project"], "within 30 days every member can": [], "5 projects each of us sees": [], "100 API calls per hour": ["hour"],
                       "300 requests in 5 minutes": [], "3 files a user added": [], "Pay $5. Each month we ask": [], "30 days each time": []},
                "ar": {"100 طلب في الدقيقة": ["minute"], "5 دولارات لكل مستخدم في الشهر": ["month", "user"], "ثلاث مرات أسبوعيًا": ["week"], "30 يومًا يمكن لكل عضو": [], "3 ملفات في اليوم الأول": [], "50 طلبًا في الشهر الماضي": []}}.items():
            for text, units in table.items():
                with self.subTest(text):
                    self.assertEqual([*facts(text, tag)[0].per], units)

    def test_packs_can_be_added(self):
        self.assertTrue(supported("ar-EG") and supported("en"))
        self.assertFalse(supported("tlh"))
        self.assertTrue(facts("1.000 Tage", "de")[0].ambiguous)
        register(Language("xx", decimal=",", group=".", units={"tage": "day"}))
        self.assertEqual(self.read("1.000 Tage", "xx"), [("1000", "day", "eq")])
        self.assertIs(language("xx-YY"), language("xx"))


class DocumentTests(unittest.TestCase):
    def test_every_block_maps_back_to_its_source(self):
        body = "# A\n\nKeep **30** days &amp; `x`.\n\n- one\n- [two](b.md)\n\n| P | D |\n| - | - |\n| a | b |\n"
        document = read(body.encode(), "text/markdown")
        for block in document.blocks:
            for start in range(len(block.text)):
                a, b = block.source(start, start + 1)
                shown = body[a:b]
                self.assertTrue(shown == block.text[start] or shown == "&amp;" or not block.runs, (block, start, shown))
        self.assertEqual([b.form for b in document.blocks if b.form != "link"], ["heading", "paragraph", "list_item", "list_item", *["cell"] * 4])


if __name__ == "__main__":
    unittest.main()
