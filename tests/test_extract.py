"""Parsers keep exact positions and refuse syntax they cannot interpret."""
from __future__ import annotations

from dataclasses import replace
from decimal import Decimal
import json
from pathlib import Path
import random
import sys
import time
import tomllib
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests")]

from kazproof.domain.errors import InvalidInput
from kazproof.extract import statements
from kazproof.extract.documents import read
from kazproof.extract.languages import Language, language, register, supported
from kazproof.extract.python import Module
from kazproof.extract.quantities import convert, counted, facts, named, numbered, numerals, rhythms
from kazproof.extract.statements import extract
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

    def test_yaml_text_over_several_lines(self):
        for text, wanted in (("a: one\n  two\n\n  three # c\nb: 1\n", {"a": "one two\nthree", "b": 1}), ("a: 30\n  days\n", {"a": "30 days"}), ("- one\n  two\n- 3\n", ["one two", 3]),
                             ("a: 'it''s\n  so' # c\n", {"a": "it's so"}), ('a: "one\\\n   \\ two\n  three\\n"\n', {"a": "one two three\n"}), ('a: "\\x41\\u0628\\U0001F600\\e"\n', {"a": "A\u0628\U0001f600\x1b"}),
                             ("a: 'x: y\n\n  # no comment'\n", {"a": "x: y\n# no comment"}), ("a:\n  b: one\n     two\n  c: 2\n", {"a": {"b": "one two", "c": 2}})):
            with self.subTest(text):
                node = parse(text, "application/yaml")
                self.assertEqual(node.plain(), wanted)
        text = "a: |\n  ---\n  # x\n  \tb: 1\n  %d\n  ...\nc: 2\n"  # Marks of a file mean nothing inside of a text.
        self.assertEqual(parse(text, "application/yaml").plain(), {"a": "---\n# x\n\tb: 1\n%d\n...\n", "c": 2})
        node = parse("a: one\n  two # c\nb: 1\n", "application/yaml").members["a"]
        self.assertEqual("a: one\n  two # c\nb: 1\n"[node.begin:node.end], "one\n  two")

    def test_random_yaml_matches_an_independent_parser(self):
        try:
            import yaml
        except ImportError:
            self.skipTest("PyYAML is not installed")
        words = ("Records", "30", "it's", 'say "x"', "a#b", "#c", "x:", "سجل", "-", "50%", "\\", "true", "[a]", "{b}", "a,b", "&c", "*d", "'q'", "end.")
        for seed in range(400):
            dice = random.Random(seed)
            value = {key: "".join(dice.choice(words) + dice.choice((" ", " ", " ", "\n", "\n\n")) for _ in range(dice.randint(1, 25))).strip() for key in ("a", "b")}
            text = yaml.safe_dump(value, width=dice.choice((20, 40, 80)), allow_unicode=seed % 2 == 0, default_style=dice.choice((None, '"', "'")))
            with self.subTest(text):
                self.assertEqual(parse(text, "application/yaml").plain(), value)

    def test_unsupported_or_broken_input_is_refused(self):
        for kind, text in [("application/json", '{"a": 1, "a": 2}'), ("application/json", "[1,]"), ("application/json", "[" * 100),
                           ("application/yaml", "a: &x 1\nb: *x\n"), ("application/yaml", "a: !!python/object x\n"), ("application/yaml", "a: 1\na: 2\n"),
                           ("application/yaml", "a: one\n  two: 2\n"), ("application/yaml", "a: one # c\n  two\n"), ("application/yaml", "a: 'one\n  two\n"), ("application/yaml", "a: 'x'\n  two\n"), ("application/yaml", 'a: "\\q"\n'), ("application/yaml", "a:\n\tb: 1\n"), ("application/yaml", "a:\n  b: 1\n\tc: 2\n"), ("application/yaml", "a:\n  \tb: 1\n"), ("application/yaml", "a: 1\n---\nb: 2\n"),
                           ("application/toml", "a = "), ("text/csv", "a,b\n1\n"), ("text/csv", "a,a\n1,2\n"), ("text/x-ini", "novalue\n")]:
            with self.subTest(text=text), self.assertRaises(Malformed):
                parse(text, kind)
        many = "1" * 5000  # Python converts so many digits only on demand.
        for kind, text in [("application/json", f'{{"a": {many}}}'), ("application/json", f'{{"a": 1e{many}}}'), ("application/jsonl", f'{{"a": {many}}}\n'), ("application/toml", f"a = {many}\n"), ("application/yaml", f"a: {many}\n"), ("application/yaml", f"a: 1e{many}\n")]:
            with self.subTest(kind=kind, text=text[:12]), self.assertRaisesRegex(Malformed, "cannot be read"):
                parse(text, kind)
        for body in (b'<!DOCTYPE x [<!ENTITY a "b">]><x>&a;</x>', b"<a><b></a>", b"", *(b'<?xml version="1.0" encoding="%s"?><a>b</a>' % x for x in (b"no-such-code", b"utf-7", b"shift_jis"))):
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

    def test_how_often_something_happens(self):
        for tag, table in {
                "en": {"Backups run every night": "every day", "Runs hourly": "every hour", "every other week": "every 2 weeks", "every second day": "every 2 days", "every second": "every second", "twice a week": "2 times per week",
                       "once a month": "every month", "three times a day": "3 times per day", "every 90 days": "every 90 days", "once every 24 hours": "every 24 hours", "every business day": "every workday", "every weekday": "every workday",
                       "every half hour": "every 30 minutes", "a quarterly report": "every quarter", "Daily reports": "every day", "every file": "", "$5 every month": "", "It costs $30 annually": "", "semi-annually": "", "every Monday": "", "in the morning": ""},
                "ar": {"كل ساعة": "every hour", "وكل ليلة": "every day", "كل أسبوعين": "every 2 weeks", "النسخة اليومية": "every day", "مرتين في الأسبوع": "2 times per week", "مرة كل ساعة": "every hour", "كل ثلاثة أشهر": "every 3 months",
                       "كل يوم عمل": "every workday", "تقرير نصف سنوي": "every 6 months", "كل ربع سنة": "every 3 months", "كل ملف": "", "كل الأيام": "", "كل يوم اثنين": "", "5 دولارات شهريًا": "", "أزرق ليلي": ""}}.items():
            for text, told in table.items():
                with self.subTest(text):
                    self.assertEqual(", ".join(map(str, rhythms(text, tag))), told)
        same = [rhythms(t, tag)[0].pace for t, tag in (("weekly", "en"), ("every 7 days", "en"), ("أسبوعيًا", "ar"), ("once a week", "en"))]
        self.assertEqual(len(set(same)), 1)
        self.assertEqual(rhythms("every 3 months", "en")[0].pace, rhythms("quarterly", "en")[0].pace)

    def test_spans_of_one(self):
        for tag, table in {
                "en": {"Files are kept for a year.": ("1", "year", "eq"), "We answer within a business day.": ("1", "workday", "le"), "less than an hour": ("1", "hour", "lt"), "after a while": None, "for a second time": None,
                       "after a day or two": None, "for a file": None, "a year ago": None},
                "ar": {"لمدة سنة": ("1", "year", "eq"), "خلال يوم عمل": ("1", "workday", "le"), "أقل من ساعة": ("1", "hour", "lt"), "خلال اليوم": None, "خلال شهر يناير": None, "خلال شهر رمضان": None}}.items():
            for text, value in table.items():
                with self.subTest(text):
                    self.assertEqual(self.read(text, tag), [value] if value else [])

    def test_days_and_months_by_name(self):
        for tag, table in {
                "en": {"Closed on Sundays and Mondays": "Sunday Monday", "closed on fridays": "Friday", "Open in March": "March", "They march on": "", "You may leave in May": "May", "May I leave?": "", "On 3 May 2027": ""},
                "ar": {"مغلق أيام الأحد والاثنين": "Sunday Monday", "كل يوم ثلاثاء": "Tuesday", "أحد الملفات": "", "في تموز وآب": "July August", "في 3 مايو 2027": ""}}.items():
            for text, names in table.items():
                with self.subTest(text):
                    self.assertEqual(" ".join(x.name for x in named(text, tag)), names)
                    self.assertTrue(all(text[x.start:x.end].strip() for x in named(text, tag)))

    def test_one_weekday_is_no_amount_of_days(self):
        for text in ("يوم اثنين", "كل يوم اثنين نجتمع"):
            self.assertEqual((self.read(text, "ar"), [x.name for x in named(text, "ar")]), ([], ["Monday"]))
        self.assertEqual(self.read("يومين اثنين", "ar"), [("2", "day", "eq")])

    def test_times_of_day(self):
        """A question mark stands behind a time that does not say which half of the day it means."""
        for tag, table in {
                "en": {"at 02:00 UTC": "02:00", "open at 9:30 and closed at 18:00": "09:30 18:00", "open at 9:30": "09:30?", "from 9 am to 5:30 p.m.": "09:00 17:30", "call between 9 and 5 pm": "09:00? 17:00", "2-4 pm": "02:00? 16:00", "at noon and at midnight": "12:00 00:00",
                       "at five o'clock": "05:00?", "12 am, 12 pm and 12:30 a.m.": "00:00 12:00 00:30", "9 at night, 2 at night": "21:00 02:00", "at 9.50 pm": "21:50", "until 24:00": "00:00",
                       "a scale of 1:10": "", "16:09 aspect ratio": "", "1:32:10": "", "2027-07-02T10:00:00Z": "", "5 GB at night": "", "25:00": "", "9:75": "", "I am 9": "", "within 24 hours": ""},
                "ar": {"من الساعة 9 صباحًا حتى الساعة 5 مساءً": "09:00 17:00", "في الساعة ٩:٣٠ مساءً": "21:30", "الساعة الثانية عشرة ظهرًا": "12:00", "الساعة الثانية والنصف بعد الظهر": "14:30", "الساعة السابعة والربع": "07:15?", "الساعة الواحدة ظهرًا": "13:00",
                       "الساعة ١١ ليلًا والساعة ٢ ليلًا": "23:00 02:00", "عند منتصف الليل": "00:00", "الساعة 5:15 م": "17:15", "الساعة 9": "09:00?",
                       "طول الكابل 5 م": "", "على مدار الساعة": "", "100 طلب في الساعة": "", "خلال 24 ساعة": "", "الساعة الأولى مجانية": "", "مقياس 1:50": ""}}.items():
            for text, times in table.items():
                with self.subTest(text):
                    self.assertEqual(" ".join(f"{f.value}{'?' if f.ambiguous else ''}" for f in facts(text, tag) if f.kind == "clock"), times)

    def test_before_and_after(self):
        for tag, table in {
                "en": {"before 2 pm": ("before", ""), "until 1 July 2027": ("until", ""), "from 1 July 2027": ("from", ""), "after 14 days": ("after", ""), "14 days before the end": ("", "before"), "14 days from the order": ("", "after"), "not before 1 July 2027": ("after", ""),
                       "no later than 1 July 2027": ("before", ""), "on 1 July 2027": ("", ""), "after 5 attempts": ("", ""), "until 5 days pass": ("", "")},
                "ar": {"قبل الساعة 2 ظهرًا": ("before", ""), "حتى 1 يوليو 2027": ("until", ""), "اعتبارًا من 1 يوليو 2027": ("from", ""), "بعد 14 يومًا": ("after", ""), "14 يومًا قبل النهاية": ("", "before"), "في 1 يوليو 2027": ("", "")}}.items():
            for text, side in table.items():
                with self.subTest(text):
                    self.assertEqual(facts(text, tag)[0].side, side)

    def test_weights_lengths_and_temperatures(self):
        said = lambda text, tag="en": [(str(f.value), f.unit, f.operator) for f in facts(text, tag)]  # noqa: E731
        self.assertEqual(said("Less than 8 °C, above 46.4 degrees Fahrenheit, 2 lb, 500 g, 3 ft and 2 l."),
                         [("8", "celsius", "lt"), ("46.4", "fahrenheit", "gt"), ("2", "lb", "eq"), ("500", "gram", "eq"), ("3", "foot", "eq"), ("2", "liter", "eq")])
        self.assertEqual(said("أقل من 8 درجات مئوية و 3 لترات، دون سن 14 عامًا", "ar"), [("8", "celsius", "lt"), ("3", "liter", "eq"), ("14", "year", "lt")])
        self.assertEqual(said("The 5G network and 3D models.")[0][1], None)
        self.assertEqual((convert(Decimal(8), "celsius", "fahrenheit"), convert(Decimal(32), "fahrenheit", "celsius"), convert(Decimal(1), "foot", "inch")), (Decimal("46.4"), 0, 12))
        self.assertEqual(facts("8 °C", "en")[0].base, facts("46.4 °F", "en")[0].base)

    def test_a_number_that_is_a_name(self):
        said = lambda text, tag="en": [(x.kind, sorted(x.names)) for x in numbered(text, tag)]  # noqa: E731
        self.assertEqual(said("Room 12 and gates A holds 40 people."), [("room", ["12"]), ("gate", ["a"])])
        self.assertEqual(said("Rooms 12 to 14 and 20 are closed."), [("room", ["12", "13", "14", "20"])])
        self.assertEqual(said("القاعة رقم ٣ والغرفة 12", "ar"), [("hall", ["3"]), ("room", ["12"])])
        self.assertEqual([str(f.value) for f in facts("Room 12 holds 40 people.", "en")], ["40"])
        for text in ("Open the gate 5 minutes before the start.", "Each room 5 people.", "The room a guest uses.", "Port 443 is open."):
            self.assertEqual(said(text), [], text)

    def test_how_many_of_a_thing(self):
        said = lambda text, tag="en": [(word, str(f.value), f.operator) for word, f in counted(text, tag)]  # noqa: E731
        self.assertEqual(said("Two doctors sign at least 3 forms."), [("doctors", "2", "eq"), ("forms", "3", "ge")])
        self.assertEqual((said("يوقع ثلاثة أطباء.", "ar"), said("يوقع طبيب واحد.", "ar")), ([("أطباء", "3", "eq")], [("طبيب", "1", "eq")]))
        self.assertEqual((said("One of the doctors signs."), said("Room 12 closes.")), ([], []))

    def test_long_runs_take_no_time(self):
        started = time.monotonic()
        for sign in ("x", "1.", "ب", " ", "'", " #", ":", "_a", "(", "a-"):
            line = sign * (200_000 // len(sign))
            for kind, text in (("text/markdown", f"# T\n\nText {line} is 5 days.\n"), ("application/yaml", f"a: b\nText {line} is c\n"), ("text/x-java-properties", f"a = b{line} c\n")):
                try:
                    extract(read(text.encode("utf-8"), kind), "en")
                except Malformed:
                    pass  # Only the time counts here.
        self.assertLess(time.monotonic() - started, 60)

    def test_a_long_text_says_what_its_sentences_say(self):
        """Long texts are read in pieces. Reading them whole took minutes for a log of 150 KB."""
        for tag, sentences in {
                "en": ("Exports are kept for 30 days, at most 5 per user and month. ", "The job ends at 2:30 pm on 3 May 2027. ", "Guests see nothing. ", "It costs $1,200.50 without a limit.\n", "Wait for twenty five minutes, version 2.4.1 does not need it. "),
                "ar": ("تُحفظ الملفات لمدة 30 يومًا. ", "تنتهي المهمة الساعة ٩:٣٠ مساءً في 3 مايو 2027. ", "لا يرى الضيوف شيئًا. ", "التكلفة ١٬٥٠٠٫٥ ريال بلا حدود.\n", "انتظر خمسة وعشرين دقيقة. ")}.items():
            draw = random.Random(4)
            chosen = [draw.choice(sentences) for _ in range(400)]
            text, expected, at = "".join(chosen), [], 0
            for sentence in chosen:
                expected += [(str(f.value), f.unit, f.operator, f.per, f.start + at, f.end + at) for f in facts(sentence, tag)]
                at += len(sentence)
            self.assertEqual([(str(f.value), f.unit, f.operator, f.per, f.start, f.end) for f in facts(text, tag)], expected)

    def test_packs_can_be_added(self):
        self.assertTrue(supported("ar-EG") and supported("en"))
        self.assertFalse(supported("tlh"))
        self.assertTrue(facts("1.000 Tage", "de")[0].ambiguous)
        register(Language("xx", decimal=",", group=".", units={"tage": "day"}))
        self.assertEqual(self.read("1.000 Tage", "xx"), [("1000", "day", "eq")])
        self.assertIs(language("xx-YY"), language("xx"))


class Counted(tuple):
    """How often somebody looked at all of these."""
    count = 0

    def __iter__(self):
        self.count += 1
        return super().__iter__()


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

    def test_a_long_page_takes_no_longer_than_its_length(self):
        """A search that starts again at every sign blocks the whole program for minutes, because nothing else runs beside it."""
        runs = "".join("`" * n + "a" for n in range(700))
        for name, text in {"back quotes": runs, "back quotes in a table": f"|a{runs}|\n|-|", "marks that nothing closes": "{{" * 60_000 + "{%" * 60_000 + "<!--" * 60_000,
                           "containers": "\n:::a" * 12_000, "closed containers": "\n:::a\n:::b\n:::\n:::" * 4_000, "short words with a stop": "A b. " * 12_000, "stops": "." * 60_000 + "a"}.items():
            with self.subTest(name):
                began = time.perf_counter()
                extract(read(f"Text {text}\n\nA lamp is lent for 3 days.\n".encode(), "text/markdown"), "en")
                self.assertLess(time.perf_counter() - began, 10)

    def test_thousands_of_code_pieces_in_one_paragraph(self):
        """Every sentence asks for its place and its code. None of them may look at all the others."""
        many = 40_000
        document = read(("# A\n\n" + " ".join(f"`a{n}`" for n in range(many)) + "\n").encode(), "text/markdown")
        block, inside = document.blocks[1], statements._within(document.blocks[1].codes)
        began = time.perf_counter()
        for start, end in block.codes:
            a, b = block.source(start, end)
            self.assertEqual(document.text.text[a:b], block.text[start:end])
            self.assertEqual(inside(start, end), [(0, end - start)])
        self.assertLess(time.perf_counter() - began, 10)
        document = read(("# A\n\n" + " ".join(f"Use `a{n}`." for n in range(500)) + "\n").encode(), "text/markdown")
        told = Counted(document.blocks[1].codes)
        document.blocks[1] = replace(document.blocks[1], codes=told)
        self.assertEqual(len(extract(document, "en").statements), 500)
        self.assertLess(told.count, 10)
        nested = statements._within([(5, 10), (0, 15), (20, 22)])  # In the order in which they were given.
        self.assertEqual((nested(0, 20), nested(5, 30), nested(1, 9)), ([(5, 10), (0, 15)], [(0, 5), (15, 17)], []))

    def test_marks_that_end_only_once(self):
        body = "A {{ b {{ c }} d {{ e <!-- f <!-- g --> h <!-- i `` j ` k `` l ` m\n"
        document = read(body.encode(), "text/markdown")
        self.assertEqual([b.text for b in document.blocks], ["A {{ b {{ c }} d {{ e  h <!-- i j ` k l ` m"])
        self.assertEqual([body[p.start:p.end] for p in document.problems], ["{{ b {{ c }}"])

    def test_a_page_that_is_nested_too_deeply(self):
        for text in ("".join("  " * n + "- a\n" for n in range(1000)), ">" * 5000 + " a", "\n".join(":::a" for _ in range(300)) + "\n:::" * 300):
            with self.subTest(text[:20]), self.assertRaisesRegex(InvalidInput, "nested too deeply"):
                read(text.encode(), "text/markdown")
        deep = read("".join("  " * n + "- a\n" for n in range(50)).encode(), "text/markdown")
        self.assertEqual(max(b.attrs["depth"] for b in deep.blocks), 50)


if __name__ == "__main__":
    unittest.main()
