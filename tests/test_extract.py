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
from kazproof.extract.languages import Language, key, language, naming, register, supported
from kazproof.extract.python import Module
from kazproof.extract.quantities import convert, counted, facts, label_unit, named, numbered, numerals, rhythms
from kazproof.extract.statements import analyse, extract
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
    def test_a_limit_behind_a_number(self):
        for text, tag, wanted in (("ملف محدد مستخدم واحد", "ar", "le"), ("ملف محدد لـ 3 مستخدمين على الأقل", "ar", "ge"), ("مقتصر على 3 مستخدمين", "ar", "le"), ("3 مستخدمين على الأكثر", "ar", "le"),
                                  ("a limited 3 users or more", "en", "ge"), ("limited to 3 users", "en", "le")):
            with self.subTest(text):
                self.assertEqual([x[2] for x in self.read(text, tag)], [wanted])

    def test_a_percentage_in_arabic_words(self):
        """`90 بالمئة` was read as 9000, because `مئة` alone multiplies."""
        for text, value in (("الخصم 90 بالمئة", 90), ("الخصم 90 بالمائة", 90), ("الخصم 90 في المئة", 90), ("خصم ٥ في المائة من السعر", 5), ("الخصم تسعون بالمئة", 90), ("مئة بالمئة", 100), ("خصم 12.5 بالمئة", "12.5")):
            with self.subTest(text):
                self.assertEqual(self.read(text, "ar"), [(str(value), "percent", "eq")])
        for text, value in (("مئة مستخدم", 100), ("3 مئة مستخدم", 300), ("خمس مئة مستخدم", 500), ("3 آلاف مستخدم", 3000)):
            with self.subTest(text):
                self.assertEqual(self.read(text, "ar"), [(str(value), "user", "eq")])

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
        self.assertEqual(self.read("مدة الاحتفاظ ٣٠ يومًا، ولا تقل عن ١٬٥٠٠٫٥ ريال", "ar"), [("30", "day", "eq"), ("1500.5", "riyal", "ge")])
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

    def test_how_many_times(self):
        for text, value in (("It can be changed once.", "eq 1"), ("It works only once.", "eq 1"), ("It can be changed twice.", "eq 2"), ("at most twice", "le 2"), ("The rooms are cleaned twice, once in the morning.", "eq 2 eq 1"), ("once a year", ""), ("twice per day", ""), ("Call at once.", ""), ("twice as fast", ""), ("twice the price", ""), ("once more", ""), ("once you have paid", ""),
                            ("It was once a factory.", ""), ("It is serviced once a season.", "eq 1"), ("It works twice per customer.", "eq 2"), ("once every six months", ""), ("once a school year", "eq 1"), ("Once inside, close the door.", "")):
            with self.subTest(text):
                self.assertEqual(" ".join(f"{f.operator} {f.value}" for f in facts(text, "en") if f.unit == "time"), value)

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

    def test_a_number_before_the_hour(self):
        """`في القاعة 1 الساعة 09:30` was read as one hour, and two halls then contradicted each other by an hour."""
        said = lambda text: ([(x.kind, sorted(x.names)) for x in numbered(text, "ar")], [(str(f.value), f.unit or f.kind) for f in facts(text, "ar")])  # noqa: E731
        for text, name, values in (("يفتح المتجر في القاعة 1 الساعة 09:30.", ("hall", ["1"]), [("09:30", "clock")]), ("في الغرفة 3 الساعة 9 صباحًا", ("room", ["3"]), [("09:00", "clock")]), ("القاعة ١ الساعة ٠٩:٣٠", ("hall", ["1"]), [("09:30", "clock")]),
                                   ("القاعة 1 والساعة 9 صباحًا", ("hall", ["1"]), [("09:00", "clock")]), ("في القاعة 1 الساعة التاسعة والنصف", ("hall", ["1"]), [("09:30", "clock")]), ("في القاعة 1 الساعة الواحدة ظهرًا", ("hall", ["1"]), [("13:00", "clock")]),
                                   ("في القاعة 1 الساعة الحادية عشرة صباحًا", ("hall", ["1"]), [("11:00", "clock")])):
            with self.subTest(text):
                names, found = said(text)
                self.assertEqual((names, [x for x in found if x[1] != "number"]), ([name], values))
        for text, values in (("الطابق 2 الدقيقة 15", {"number"}), ("الطابق 2 الدقيقة الخامسة", {"number"}), ("الفصل 2 الأسبوع 3", {"number"}), ("يبدأ العرض بحضور 20 الساعة 8 مساءً", {"number", "clock"}), ("عام 2026 الساعة 9 صباحًا", {"period", "clock"}), ("القاعة ثلاثة الساعة 9 صباحًا", {"clock"})):
            with self.subTest(text):
                self.assertLessEqual({unit for _, unit in said(text)[1]}, values)

    def test_an_amount_of_hours_stays_one(self):
        """The other direction: these are spans of time, also with an article, a time or a number near them."""
        for text, values in (("بعد 1 ساعة", ["1 hour"]), ("يستغرق 3 ساعات.", ["3 hour"]), ("خلال ٢٤ ساعة", ["24 hour"]), ("خلال 48 ساعة", ["48 hour"]), ("خلال الـ 24 ساعة القادمة", ["24 hour"]), ("خلال الـ24 ساعة القادمة", ["24 hour"]), ("خلال ال24 ساعة القادمة", ["24 hour"]), ("للـ48 ساعة التالية", ["48 hour"]),
                             ("خلال 24 الساعة القادمة", ["24 hour"]), ("خلال 24 الساعة الأولى", ["24 hour"]), ("خلال 24 الساعة", ["24 hour"]), ("بعد 3 ساعات 20 دقيقة", ["3 hour", "20 minute"]), ("الفيلم 90 دقيقة الساعة 9 مساءً", ["90 minute", "21:00 None"]), ("القاعة 1 تُغلق بعد 3 ساعات", ["3 hour"])):
            with self.subTest(text):
                self.assertEqual([f"{f.value} {f.unit}" for f in facts(text, "ar") if f.unit or f.kind != "number"], values)
        self.assertEqual([(f.value, f.unit) for f in facts("النموذج إل24 جديد", "ar")], [])  # A letter before a number still makes a code of it.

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

    def test_an_age_counts_years(self):
        for text, tag, value in (("Children under 12 pay less.", "en", "lt 12 year"), ("Children under 6 travel by coach.", "en", "lt 6 year"), ("A child under 6 travels by coach.", "en", "lt 6 year"), ("Children under 12 months pay less.", "en", "lt 12 month"), ("For children under 12, it costs 5 dinars.", "en", "lt 12 year eq 5 dinar"), ("Patients can have an account from the age of 16.", "en", "eq 16 year"), ("Anyone aged 65 pays less.", "en", "eq 65 year"), ("Nobody under 18 may enter.", "en", "lt 18 year"),
                                 ("Students are not older than 30.", "en", "le 30 year"), ("People over 40 kilograms wait.", "en", "gt 40 kilogram"), ("Orders over 50 wait.", "en", "gt 50 None"), ("Orders from customers over 200 wait.", "en", "gt 200 None"), ("On Friday 3 trains run.", "en", "eq 3 None"), ("Rooms for guests over 40 beds.", "en", "gt 40 None"),
                                 ("الأطفال دون سن 12", "ar", "lt 12 year"), ("الأطفال دون سن الثانية عشرة", "ar", "lt 12 year"), ("الأطفال دون ١٢ عامًا", "ar", "lt 12 year"), ("ابتداءً من سن 16 عامًا", "ar", "eq 16 year"), ("المجموعات التي لا يقل عددها عن 8 سنوات", "ar", "ge 8 year")):
            with self.subTest(text):
                self.assertEqual(" ".join(f"{f.operator} {f.value} {f.unit}" for f in facts(text, tag)), value)

    def test_degrees_in_arabic_words(self):
        said = lambda text: [(str(f.value), f.unit, f.operator) for f in facts(text, "ar")]  # noqa: E731
        self.assertEqual(said("تُحفظ اللقاحات في حرارة لا تقل عن درجتين مئويتين ولا تزيد على ثماني درجات."), [("2", "celsius", "ge"), ("8", "celsius", "le")])
        self.assertEqual((said("الحرارة 8 درجات."), said("حرارة الغرفة 21 درجة مئوية.")), ([("8", "celsius", "eq")], [("21", "celsius", "eq")]))
        for text, tag in (("بين درجتين و٨ درجات مئوية", "ar"), ("between 2 °C and 8 °C", "en")):
            fact, = facts(text, tag)
            self.assertEqual((int(fact.value), int(fact.high), fact.unit), (2, 8, "celsius"))
        self.assertEqual([(int(f.value), f.high) for f in facts("between two days and five days", "en")], [(2, 5)])
        self.assertEqual([(int(f.value), f.high) for f in facts("2 days and 5 days", "en")], [(2, None), (5, None)])
        self.assertEqual((said("حصل على 8 درجات في الامتحان."), said("اصعد درجتين.")), ([("8", None, "eq")], []))

    def test_a_number_that_is_a_name(self):
        said = lambda text, tag="en": [(x.kind, sorted(x.names)) for x in numbered(text, tag)]  # noqa: E731
        self.assertEqual(said("Room 12 and gates A holds 40 people."), [("room", ["12"]), ("gate", ["a"])])
        self.assertEqual(said("Rooms 12 to 14 and 20 are closed."), [("room", ["12", "13", "14", "20"])])
        self.assertEqual(said("القاعة رقم ٣ والغرفة 12", "ar"), [("hall", ["3"]), ("room", ["12"])])
        self.assertEqual(said("الغرف 3 و4 و5 مغلقة.", "ar"), [("room", ["3", "4", "5"])])
        self.assertEqual([str(f.value) for f in facts("Room 12 holds 40 people.", "en")], ["40"])
        for text in ("Open the gate 5 minutes before the start.", "Each room 5 people.", "The room a guest uses.", "Port 443 is open."):
            self.assertEqual(said(text), [], text)

    def test_the_number_of_a_paragraph_is_no_value(self):
        for tag, table in {
                "en": {"8.2 A medical certificate is needed from the third day.": "", "8. Changes of these terms": "", "8.2.1 Certificates": "", "(3) Guests pay 5 dinars.": "5", "12) Guests pay.": "", "\u00a7 8.2 Guests pay.": "", "4.1 Invoices are due within 30 days.": "30", "8-2 Certificates are needed.": "", "8. 14 days are enough.": "14",
                       "2.5 litres of water are enough.": "2.5", "3 working days": "3", "3-5 days": "3", "3-5 people": "3", "8.2 certificates": "8.2", "2.4 GHz networks work best.": "2.4", "2.5 Mbps are enough.": "2.5", "8.2 VAT is included.": "", "8.2 FEES": "", "2.5 Million rows": "2500000", "3 people": "3", "At 8.2 A": "8.2", "5": "5", "99.5% of the time": "99.5", "9-5 Monday to Friday": "9 5"},
                "ar": {"٨-٢ تلزم شهادة طبية من اليوم الثالث.": "", "٢-٥ يدفع البالغ ١٠ دنانير.": "10", "٨-٢ شهادة طبية": "", "8.2 الشهادة الطبية": "", "٨. تغيير الشروط": "", "٣-١ يرافق الطفل شخص بالغ.": "",
                       "٢٫٥ لتر من الماء": "2.5", "٣-٥ أيام": "3", "٣-٥ أشخاص": "3", "٣ أيام عمل": "3"}}.items():
            for text, values in table.items():
                with self.subTest(text):
                    self.assertEqual(" ".join(str(f.value) for f in facts(text, tag) if f.kind in ("number", "version")), values)

    def test_two_years_are_the_name_of_a_season(self):
        for text, tag, told_ in (("The flu campaign 2026-2027 begins.", "en", "period 2026, period 2027"), ("season 2026/27", "en", "period 2026, period 2027"), ("حملة ٢٠٢٦-٢٠٢٧", "ar", "period 2026, period 2027"), ("2000-2500 dinars", "en", "number 2000"), ("rooms with 2000-2500 people", "en", "number 2000"),
                                ("since 2026", "en", "period 2026"), ("2026-10-01", "en", "date 2026-10-01")):
            with self.subTest(text):
                self.assertEqual(", ".join(f"{f.kind} {f.value}" for f in facts(text, tag)), told_)

    def test_an_amount_behind_a_name(self):
        """`باقة الفريق 8 أشخاص` was read as team no. 8, and the right Arabic page was then named as the one to correct."""
        said = lambda text, tag="ar": ([(x.kind, sorted(x.names)) for x in numbered(text, tag)], [(int(f.value), f.unit) for f in facts(text, tag) if f.kind == "number"])  # noqa: E731
        for text, value in (("تضم باقة الفريق 8 أشخاص", (8, None)), ("أجرة الحافلة 4 دنانير", (4, "dinar")), ("تتسع القاعة 40 شخصًا", (40, None)), ("تتسع الحافلة 45 راكبًا", (45, None)), ("تتسع القاعة 100 شخص", (100, None)), ("يستخدم الفريق 5 مستودعات", (5, None)), ("المجموعة 12 حقيبة", (12, None))):
            with self.subTest(text):
                self.assertEqual(said(text), ([], [value]))
        self.assertEqual((said("البوابتان 3 و4 مغلقتان.")[0], said("المصعد 6 معطل.")[0], said("المصعد 6 ركاب")), ([("gate", ["3", "4"])], [("lift", ["6"])], ([], [(6, None)])))
        self.assertEqual((said("Team 8 people", "en"), said("Bus 4 dinars", "en")), (([], [(8, None)]), ([], [(4, "dinar")])))
        for text, tag, names in (("الغرفة 12", "ar", ("room", "12")), ("الحافلة 4 تغادر الساعة 9:00", "ar", ("bus", "4")), ("الغرفة 12 في الطابق الثاني", "ar", ("room", "12")), ("البوابة 5 مفتوحة", "ar", ("gate", "5")), ("الغرفة 40 مغلقة", "ar", ("room", "40")), ("الحافلة 12 مجانًا", "ar", ("bus", "12")), ("الحافلة 4 لا تعمل", "ar", ("bus", "4")),
                                 ("Bus 4 leaves at 9:00", "en", ("bus", "4")), ("Gate 5 opens", "en", ("gate", "5")), ("Room 12 guests pay here", "en", ("room", "12")), ("Room 12 on floor 2", "en", ("room", "12"))):
            with self.subTest(text):
                self.assertIn((names[0], [names[1]]), said(text, tag)[0])

    def test_how_many_of_a_thing(self):
        said = lambda text, tag="en": [(word, str(f.value), f.operator) for word, f in counted(text, tag)]  # noqa: E731
        self.assertEqual(said("Two doctors sign at least 3 forms."), [("doctors", "2", "eq"), ("forms", "3", "ge")])
        self.assertEqual((said("يوقع ثلاثة أطباء.", "ar"), said("يوقع طبيب واحد.", "ar")), ([("أطباء", "3", "eq")], [("طبيب", "1", "eq")]))
        self.assertEqual((said("One of the doctors signs."), said("Room 12 closes.")), ([], []))
        self.assertEqual((said("paid in up to six monthly instalments"), said("paid in at most 4 monthly instalments"), said("It costs 4 dollars monthly.")), ([("instalments", "6", "le")], [("instalments", "4", "le")], []))
        self.assertEqual([facts(x, "en")[0].per for x in ("at most 4 monthly instalments", "100 requests monthly", "3 monthly")], [(), ("month",), ("month",)])

    def test_parts_of_a_unit(self):
        """`An hour and a half` was read as one hour, and then `at least an hour and a half late` agreed with `at least 60 minutes`."""
        base = lambda text, tag: [(f"{f.base.normalize():f}", f.family, f.operator) for f in facts(text, tag)]  # noqa: E731
        for tag, table in {
                "en": {"at least an hour and a half late": ("5400", "duration", "ge"), "It takes an hour and a half.": ("5400", "duration", "eq"), "one hour and a half": ("5400", "duration", "eq"), "a year and a half": ("18", "calendar", "eq"), "an hour and a quarter": ("4500", "duration", "eq"),
                       "half an hour before arrival": ("1800", "duration", "eq"), "within half a year": ("6", "calendar", "le"), "for a quarter of an hour": ("900", "duration", "eq"), "for the first quarter of an hour": ("900", "duration", "eq"), "three quarters of an hour": ("2700", "duration", "eq"),
                       "at least half a litre": ("0.5", "volume", "ge"), "half a million rows": ("500000", "count:row", "eq"), "The course lasts an hour.": ("3600", "duration", "eq"), "It takes a day.": ("86400", "duration", "eq"), "It takes a second look.": None, "It takes an hour or two.": None, "an hour": None, "after an hour": ("3600", "duration", "eq"),
                       "a half-day course": None, "the second half of the year": None, "half of the users": None, "every half hour": None},
                "ar": {"متأخرة ساعة ونصف الساعة على الأقل": ("5400", "duration", "ge"), "سنة ونصف السنة": ("18", "calendar", "eq"), "خلال ساعة ونصف": ("5400", "duration", "le"), "ساعتين ونصف الساعة": ("9000", "duration", "eq"), "ساعة وربع": ("4500", "duration", "eq"), "3 ساعات ونصف": ("12600", "duration", "eq"), "يستغرق ساعة ونصفًا": ("5400", "duration", "eq"),
                       "يُقفل الحساب ربع ساعة": ("900", "duration", "eq"), "بمدة نصف ساعة": ("1800", "duration", "eq"), "خلال نصف سنة": ("6", "calendar", "le"), "ثلاثة أرباع الساعة": ("2700", "duration", "eq"), "نصف لتر": ("0.5", "volume", "eq"),
                       "النصف الثاني من السنة": None, "نصف السنة الأول": None, "كل نصف ساعة": None, "تقرير نصف سنوي": None, "نصف المستخدمين": None, "ساعة": None, "الدورة تستغرق ساعة": ("3600", "duration", "eq"), "تدوم الساعة": None}}.items():
            for text, value in table.items():
                with self.subTest(text):
                    self.assertEqual(base(text, tag), [value] if value else [])
        self.assertEqual([str(x) for t, tag in (("every half an hour", "en"), ("كل نصف ساعة", "ar"), ("كل ربع سنة", "ar")) for x in rhythms(t, tag)], ["every 30 minutes", "every 30 minutes", "every 3 months"])

    def test_two_of_a_unit_in_one_word(self):
        for text, value in {"خلال يومي عمل": ("2", "workday", "le"), "بعد يومي عمل": ("2", "workday", "eq"), "ساعتي عمل": ("2", "workhour", "eq"), "ساعتي انتظار": ("2", "hour", "eq"), "خلال أسبوعي إجازة": ("2", "week", "le"), "دولارين": ("2", "USD", "eq"), "بدينارين": ("2", "dinar", "eq"),
                            "مترين": ("2", "meter", "eq"), "تقرير يومي": None, "عمل يومي": None, "يومي السبت والأحد": None, "شهري يناير وفبراير": None, "المستخدمين": None, "ساعتي الجديدة": None}.items():
            with self.subTest(text):
                self.assertEqual(self.read(text, "ar"), [value] if value else [])
        said = lambda text: ", ".join(map(str, rhythms(text, "ar")))  # noqa: E731
        self.assertEqual((said("خلال يومي عمل"), said("يومي السبت والأحد"), said("شهري يناير وفبراير"), said("تقرير يومي"), said("نسخ شهري")), ("", "", "", "every day", "every month"))

    def test_a_half_on_top_of_a_number_in_words(self):
        """`عشرون دينارًا ونصف` was read as one dinar and a half, because the unit seemed to stand alone."""
        for text, value in {"عشرون دينارًا ونصف": "20.5", "خمسة وعشرون دينارًا ونصف": "25.5", "خمسة عشر دينارًا وربع": "15.25", "20 دينارًا ونصف": "20.5", "مئة دينار ونصف": "100.5", "دينار ونصف": "1.5", "ثلاثة دنانير ونصف": "3.5"}.items():
            with self.subTest(text):
                self.assertEqual(self.read(text, "ar"), [(value, "dinar", "eq")])
        self.assertEqual(self.read("twenty dollars and a half"), [("20.5", "USD", "eq")])

    def test_a_bound_behind_a_denied_verb(self):
        """`Do not drive faster than 40 km/h` contradicted `drive at most 40 km/h`."""
        for text, tag, operator in (("Do not drive faster than 40 km/h.", "en", "le"), ("Never pay more than 40 dinars in cash.", "en", "le"), ("Members cannot stay longer than 40 minutes.", "en", "le"), ("Files are not kept longer than 40 days.", "en", "le"), ("It won't take less than 40 minutes.", "en", "ge"),
                                    ("We do not refund tickets older than 40 days.", "en", "gt"), ("Tickets older than 40 days are not refunded.", "en", "gt"), ("We do not take bags heavier than 40 kg.", "en", "gt"), ("No bags heavier than 40 kg are taken.", "en", "gt"),
                                    ("لا يبقى الأعضاء أكثر من 40 دقيقة.", "ar", "le"), ("لا تقد أسرع من 40 كيلومترًا في الساعة.", "ar", "le"), ("لا نقبل حقائب أثقل من 40 كيلوغرامًا.", "ar", "gt"), ("الأبواب الأعرض من 40 سنتيمترًا تلقائية.", "ar", "gt"), ("الغرف الأكثر دفئًا من 40 درجة مئوية تُغلق.", "ar", "gt")):
            with self.subTest(text):
                fact, = facts(text, tag)
                self.assertEqual((fact.operator, analyse(text, tag).polarity), (operator, "negative" if operator == "gt" and any(x in text for x in ("not", "No ", "لا ")) else "positive"))

    def test_several_without_a_number_is_no_amount(self):
        for text in ("خلال أيام قليلة", "خلال أيام", "بعد ساعات", "لمدة أيام عمل"):
            self.assertEqual(self.read(text, "ar"), [], text)
        self.assertEqual(self.read("within a few days"), [])

    def test_hours_of_work_are_a_unit_of_their_own(self):
        for text, tag in (("4 working hours", "en"), ("four business hours", "en"), ("4 ساعات عمل", "ar"), ("أربع ساعات عمل", "ar")):
            self.assertEqual(self.read(text, tag), [("4", "workhour", "eq")], text)
        self.assertEqual((convert(Decimal(8), "workhour", "hour"), convert(Decimal(8), "workhour", "workday")), (None, None))
        self.assertEqual((self.read("our working hours"), self.read("4 hours of work")), ([], [("4", "hour", "eq")]))

    def test_currencies_that_several_countries_share(self):
        for text, tag, unit in (("5 dinars", "en", "dinar"), ("٥ دنانير", "ar", "dinar"), ("خمسة عشر دينارًا", "ar", "dinar"), ("5 riyals", "en", "riyal"), ("5 دراهم", "ar", "dirham"), ("KWD 5", "en", "KWD"), ("It costs KWD 5 a month.", "en", "KWD"), ("5 KWD", "en", "KWD"), ("5 د.ك", "ar", "KWD")):
            with self.subTest(text):
                fact, = facts(text, tag)
                self.assertEqual((fact.unit, fact.family, int(fact.value)), (unit, "money", 15 if "عشر" in text else 5))
        for one, other, fits in (("KWD", "dinar", True), ("dinar", "KWD", True), ("dinar", "BHD", True), ("KWD", "BHD", False), ("dinar", "riyal", False), ("dinar", "USD", False), ("SAR", "riyal", True), ("QAR", "riyal", True)):
            self.assertEqual(convert(Decimal(5), one, other), Decimal(5) if fits else None, (one, other))
        self.assertEqual(facts("at most KWD 5 to 10", "en")[0].operator, "le")

    def test_what_costs_nothing_half_or_all(self):
        for tag, table in {
                "en": {"Bicycles travel free of charge.": "0", "Each passenger can bring 2 suitcases at no cost.": "0", "We charge nothing for children under 12.": "0", "You pay nothing for the first three hours.": "0", "Parking is free for the first 2 hours.": "0", "A second visit is free within 14 days.": "0", "It is included without extra charge.": "0",
                       "Children under 12 travel free.": "0", "Free": "0", "There is no charge for returns.": "0", "Dogs travel at half price.": "0.5", "State schools pay half the price.": "0.5", "Adults pay the full price.": "1", "Parking is not free of charge.": "0", "No fee applies to transfers.": "0", "We do not charge for water.": "0", "No fees for pupils.": "0",
                       "The free trial lasts 14 days.": "", "Feel free to call us.": "", "until enough space is free": "", "Free space is shown.": "", "sugar-free drinks": "", "You are free to choose.": "", "as soon as a colleague is free": "", "Keep the exit free.": "", "a table is free": "", "free from sugar": "", "The full price is $24.": "", "Dr. Haddad is free on Monday.": "", "The court is free after 20:00.": "", "The app is free in 5 minutes.": "", "It costs nothing but time.": "", "There is no fee code.": "",
                       "There is no cost limit.": "", "half the users": ""},
                "ar": {"تسافر الدراجات مجانًا.": "0", "الوقوف مجاني خلال أول 20 دقيقة.": "0", "النسخة الأولى مجانية.": "0", "الدخول ليس مجانيًا.": "0", "الخدمة غير مجانية.": "0", "لا تدفعون شيئًا عن أول ساعتين.": "0", "التوصيل بدون رسوم إضافية.": "0", "نرد نصف الثمن.": "0.5", "يسافر المرافق بنصف الثمن.": "0.5", "تدفع المدارس نصف السعر.": "0.5", "يدفع البالغون السعر الكامل.": "1", "لا رسوم على التحويل.": "0", "لا تُفرض رسوم على التحويل.": "0", "السعر الكامل 40 دينارًا.": "",
                       "مدة التجربة المجانية ثلاثة أسابيع.": "", "الإنترنت المجاني": "", "جلستان مجانيتان": "", "نسخة مجانية": "", "نصف المستخدمين": "", "بدون إنترنت": ""}}.items():
            for text, value in table.items():
                with self.subTest(text):
                    self.assertEqual(" ".join(str(f.value) for f in facts(text, tag) if f.family == "price"), value)
        fact = next(f for f in facts("Dogs travel at half price.", "en") if f.unit == "price")
        self.assertEqual((fact.kind, fact.operator, fact.base), ("number", "eq", Decimal("0.5")))
        self.assertIsNone(label_unit("Price"))

    def test_any_comparison_is_a_bound(self):
        for text, operator in (("faster than 75 km", "gt"), ("deeper than 3 m", "gt"), ("slower than 20 km", "lt"), ("cheaper than $5", "lt"), ("closer than 2 m", "lt"), ("no faster than 75 km", "le"), ("not slower than 20 km", "ge"), ("more expensive than $5", "gt"), ("less expensive than $5", "lt"),
                               ("rather than 5 days", "eq"), ("other than 5 days", "eq"), ("larger than 5 GB", "gt")):
            self.assertEqual(facts(text, "en")[0].operator, operator, text)
        for text, operator in (("أسرع من 75 كيلومترًا", "gt"), ("أطول من 3 أمتار", "gt"), ("أقصر من 3 أمتار", "lt"), ("أثقل من 20 كيلوغرامًا", "gt"), ("اسم من 5 أحرف", "eq"), ("أقسام من 5 أحرف", "eq")):
            self.assertEqual(facts(text, "ar")[0].operator, operator, text)

    def test_a_second_name_with_its_number(self):
        for text, values in (("Team includes 8 and Business 25.", ["8", "25"]), ("Team holds 8 people and Business 25.", ["8", "25"]), ("Start includes 2, Pro 8 and Business 25.", ["2", "8", "25"]), ("It runs on Windows 7 and Windows 8.", []), ("It supports 5 users and Windows 7.", ["5"]), ("Bring 3 and Windows 7 stays installed.", ["3"])):
            self.assertEqual([str(f.value) for f in facts(text, "en")], values, text)

    def test_two_of_a_thing_in_one_word(self):
        said = lambda text: [(str(f.value), text[f.start:f.end]) for _, f in counted(text, "ar")]  # noqa: E731
        self.assertEqual((said("تتسع باقة البداية لشخصين."), said("لك حقيبتان."), said("خذ حقيبتين معك.")), ([("2", "لشخصين")], [("2", "حقيبتان")], [("2", "حقيبتين")]))
        self.assertEqual((said("يكفي طبيبان في المناوبة."), said("يوقّع الوالدان."), said("الاسم والسعر مطلوبان.")), ([("2", "طبيبان")], [], []))
        self.assertEqual(said("شخصين اثنين"), [("2", "اثنين")])
        for text in ("يحق للموظفين الدخول.", "عنوان المكتب في لبنان", "ستين يومًا", "يوم الاثنين", "بين المدينتين حافلة", "تمرين اليوم", "الطيران فوق البحر", "لبنان وعمان", "يستخدمان الباب", "بعد حين", "بساتين المدينة"):
            self.assertEqual([x for x in said(text) if x[0] == "2"], [("2", "المدينتين")] if "المدينتين" in text else [], text)

    def test_ordinals_in_words(self):
        for tag, table in {"en": {"the twelfth day": 12, "the twenty-first page": 21, "the twenty first page": 21, "the thirtieth": 30, "the thirty-first": 31, "the 21st": 21},
                           "ar": {"دون سن الثانية عشرة": 12, "اليوم الحادي عشر": 11, "اليوم الحادي والعشرون": 21, "في اليوم الحادي والثلاثين": 31, "الصفحة الخامسة عشرة": 15}}.items():
            for text, value in table.items():
                with self.subTest(text):
                    self.assertIn(value, numerals(text, tag))
        for text, value in (("الأطفال دون سن الثانية عشرة", "lt 12"), ("الأطفال دون الثانية عشرة", "lt 12"), ("ابتداءً من سن العاشرة", "eq 10"), ("في اليوم الثاني عشر", ""), ("الطابق الثاني", "")):
            self.assertEqual(" ".join(f"{f.operator} {f.value}" for f in facts(text, "ar") if f.kind == "number"), value, text)
        for text, times in (("الساعة الحادية عشرة صباحًا", "11:00"), ("من التاسعة صباحًا إلى الثانية بعد الظهر", "09:00 14:00"), ("السابعة مساءً", "19:00"), ("من الثامنة إلى الحادية عشرة صباحًا", "08:00 11:00"), ("المرة الثانية", "")):
            self.assertEqual(" ".join(f.value for f in facts(text, "ar") if f.kind == "clock"), times, text)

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

    def test_a_word_that_stands_as_a_name(self):
        for text, tag, label, wanted in (("On Start you can add 1 branch.", "en", False, {"start": True, "branch": False}), ("A move that has not started can start.", "en", False, {"start": False}), ("The Business plan has 20 branches.", "en", False, {"business": True}), ("It is not our business.", "en", False, {"business": False}),
                                         ("Business customers pay later.", "en", False, {"business": None, "customers": False}), ("Team", "en", True, {"team": True}), ("Today we are a team of 14 people.", "en", False, {"team": False}), ("Team and Business go back 12 months.", "en", False, {"business": True, "team": None}),
                                         ("Our Prices And Plans For Every Team", "en", False, {"team": None}), ("Closed on Monday in March.", "en", False, {"monday": None, "march": None}), ("Business plans include support.", "en", False, {"business": True}), ("Upgrade from Basic to Gold.", "en", False, {"basic": True, "gold": True, "from": False}), ("The gold plan has 3 halls.", "en", False, {"gold": None}), ("A gold ring was found.", "en", False, {"gold": False}),
                                         ("باقة الفريق تشمل 8 أشخاص", "ar", False, {key("الفريق"): True, key("أشخاص"): None}), ("الفريق", "ar", True, {key("الفريق"): True})):
            with self.subTest(text):
                found = naming(text, tag, label)
                self.assertEqual({w: found[w] for w in wanted}, wanted)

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
