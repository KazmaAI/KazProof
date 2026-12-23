"""Read the texts of programs from every supported format and compare them. A labelled set measures the comparison."""
from __future__ import annotations

import json
from pathlib import Path
import random
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests")]
from kazproof.compare.catalogs import compare_catalogs
from kazproof.domain.errors import InvalidInput
from kazproof.extract.catalogs import Message, bare, categories, choices, is_catalog, markup, read_messages, slots, spread
from kazproof.sources.manifest import media_type
from support.site import told
from support.translation import catalogs, differences

PO = '''# A template in English.
msgid ""
msgstr ""
"Language: ar\\n"
"Plural-Forms: nplurals=6; plural=(n==0 ? 0 : 1);\\n"

#: app.py:10
msgid "Save"
msgstr "حفظ"

msgctxt "menu"
msgid "Open"
msgstr ""

#, fuzzy, python-format
msgid "Hello %s"
msgstr "مرحبا"

msgid "%d file"
msgid_plural "%d files"
msgstr[0] "لا ملفات"
msgstr[1] "ملف واحد"

msgid ""
"A long text \\"with\\" quotes\\n"
"and two lines"
msgstr "نص"

#~ msgid "Gone"
#~ msgstr "قديم"
'''
XLIFF = '''<?xml version="1.0"?>
<xliff version="1.2"><file source-language="en" target-language="ar"><body>
<trans-unit id="a"><source>Save <x id="1"/></source><target state="needs-translation">حفظ <x id="1"/></target></trans-unit>
<trans-unit id="b" resname="menu.open"><source>Open</source></trans-unit>
<trans-unit id="c" translate="no"><source>v1</source></trans-unit>
</body></file></xliff>'''
XLIFF2 = '''<xliff version="2.0" srcLang="en" trgLang="ar"><file id="f"><unit id="a"><segment><source>One.</source><target>واحد.</target></segment><segment state="initial"><source>Two.</source><target>اثنان.</target></segment></unit></file></xliff>'''
ANDROID = '''<resources xmlns:xliff="urn:x">
<string name="save">Save</string>
<string name="told">"It\\'s <b>done</b>"</string>
<string name="brand" translatable="false">Orbit</string>
<string name="alias">@string/save</string>
<string name="hello">Hello <xliff:g id="who">%1$s</xliff:g></string>
<plurals name="files"><item quantity="one">%d file</item><item quantity="other">%d files</item></plurals>
<string-array name="days"><item>Monday</item><item>Tuesday</item></string-array>
</resources>'''


def read(name: str, text: str | bytes | dict, tag: str = "ar"):
    data = json.dumps(text, ensure_ascii=False) if isinstance(text, dict) else text
    return read_messages(data if isinstance(data, bytes) else data.encode("utf-8"), name, media_type(name), tag)


def texts(name: str, text: str | bytes | dict, tag: str = "ar") -> dict[str, str]:
    return dict(read(name, text, tag).texts())


class ReaderTests(unittest.TestCase):
    def test_data_files_with_the_same_texts(self):
        wanted = {"menu.open": "Open", "menu.save": "Save", "list[0]": "One"}
        for name, text in (("en.json", '{"menu": {"open": "Open", "save": "Save"}, "list": ["One"], "count": 3, "on": true, "none": null}'),
                           ("en.yaml", 'menu:\n  open: Open\n  "save": Save\nlist:\n  - One\ncount: 3\n'), ("en.yml", "en:\n  menu:\n    open: Open\n    save: Save\n  list: [One]\n"),
                           ("en.toml", 'list = ["One"]\ncount = 3\n[menu]\nopen = "Open"\nsave = "Save"\n')):
            with self.subTest(name):
                self.assertEqual(texts(name, text, "en"), wanted)

    def test_only_the_expected_language_is_taken_for_a_wrapper(self):
        self.assertEqual(texts("a.json", {"ar": {"save": "حفظ"}}), {"save": "حفظ"})
        self.assertEqual(texts("a.json", {"en": {"save": "حفظ"}}), {"en.save": "حفظ"})
        self.assertEqual(read("a.json", {"pt_BR": {"a": "x"}}, "pt-BR").language, "pt_BR")

    def test_remarks_for_translators_are_no_texts(self):
        found = read("app_ar.arb", {"@@locale": "ar", "title": "عنوان", "@title": {"description": "Page title"}})
        self.assertEqual((dict(found.texts()), found.language), ({"title": "عنوان"}, "ar"))
        self.assertEqual(texts("m.json", {"save": {"message": "Save", "description": "Button"}}, "en"), {"save": "Save"})
        self.assertEqual(texts("m.json", {"mail": {"message": "Mail", "body": "Text"}}, "en"), {"mail.message": "Mail", "mail.body": "Text"})

    def test_counted_texts_in_both_spellings(self):
        for text in ({"files_one": "{{count}} file", "files_other": "{{count}} files"}, {"files": {"one": "{{count}} file", "other": "{{count}} files"}}):
            with self.subTest(text):
                message = read("en.json", text, "en").items["files"]
                self.assertEqual((message.text, message.forms), ("{{count}} files", (("one", "{{count}} file"), ("other", "{{count}} files"))))
        self.assertEqual(texts("en.json", {"plan_one": "Plan one", "plan_two": "Plan two"}, "en"), {"plan_one": "Plan one", "plan_two": "Plan two"})
        self.assertEqual(texts("en.json", {"side": {"one": "This", "third": "That", "other": "Rest"}}, "en"), {"side.one": "This", "side.third": "That", "side.other": "Rest"})

    def test_gettext(self):
        found = read("ar.po", PO)
        self.assertEqual((found.language, found.forms), ("ar", 6))
        self.assertEqual({k: (m.text, m.state, m.line) for k, m in found.items.items()},
                         {"Save": ("حفظ", "", 8), "Open (menu)": ("", "", 11), "Hello %s": ("مرحبا", "fuzzy", 16), "%d file": ("ملف واحد", "", 19), 'A long text "with" quotes\nand two lines': ("نص", "", 24)})
        self.assertEqual(found.items["%d file"].forms, (("0", "لا ملفات"), ("1", "ملف واحد")))
        self.assertEqual(dict(found.texts())["Open (menu)"], "Open")

    def test_string_tables(self):
        text = '/* A remark\n with "quotes" */\n"save" = "Say \\"hi\\"\\n\\U0041";\n// "no" = "no";\nopen="Open" ;\n"save" = "Again";\n'
        found = read("en.strings", text, "en")
        self.assertEqual({k: (m.text, m.line) for k, m in found.items.items()}, {"save": ('Say "hi"\nA', 3), "open": ("Open", 5)})
        self.assertEqual([m.text for m in found.twice], ["Again"])
        self.assertEqual(texts("en.strings", '"a" = "b";'.encode("utf-16"), "en"), {"a": "b"})

    def test_properties(self):
        text = "# A remark\n! another\nsave = Save\nopen: Open \\\n   the file\nempty=\nkey\\ with\\ spaces=\\u0645\\u0631\\u062d\\u0628\\u0627\npath=C\\:\\\\temp\n"
        self.assertEqual(texts("app.properties", text, "en"), {"save": "Save", "open": "Open the file", "empty": "", "key with spaces": "مرحبا", "path": "C:\\temp"})

    def test_xliff(self):
        found = read("ar.xlf", XLIFF)
        self.assertEqual({k: (m.text, m.state, m.source[0][1]) for k, m in found.items.items()}, {"a": ('حفظ <x id="1"/>', "needs-translation", 'Save <x id="1"/>'), "menu.open": ("", "", "Open")})
        self.assertEqual(found.language, "ar")
        self.assertEqual({k: (m.text, m.state, m.source[0][1]) for k, m in read("ar.xliff", XLIFF2).items.items()}, {"a": ("واحد. اثنان.", "initial", "One. Two.")})

    def test_android(self):
        found = read("res/values/strings.xml", ANDROID, "en")
        self.assertEqual({k: m.text for k, m in found.items.items()}, {"save": "Save", "told": "It's <b>done</b>", "hello": "Hello %1$s", "files": "%d files", "days[0]": "Monday", "days[1]": "Tuesday"})
        self.assertEqual(found.items["files"].forms, (("one", "%d file"), ("other", "%d files")))

    def test_resx(self):
        text = '<root><resheader name="version"><value>2.0</value></resheader><data name="Save" xml:space="preserve"><value>Save</value><comment>Button</comment></data><data name="Icon" type="System.Drawing.Bitmap"><value>a.png</value></data></root>'
        self.assertEqual(texts("Strings.resx", text, "en"), {"Save": "Save"})

    def test_what_is_no_catalog_is_refused_and_never_read_as_empty(self):
        for name, text, part in (("a.json", "[1]", "expected texts with keys"), ("a.json", '{"a": ', "expected"), ("a.xml", "<html/>", "its first element is html"), ("a.po", "msgid Save\n", "expected msgid or msgstr"),
                                 ("a.po", '"text"\n', "a text without a name"), ("a.strings", '"a" = "b"\n"c" = "d";', 'expected "key"'), ("a.strings", "a = ;", 'expected "key"'), ("a.xlf", "<xliff>", "not well-formed XML"),
                                 ("a.md", "# Text", "no known format"), ("a.resx", "<!DOCTYPE a [<!ENTITY b \"c\">]><root/>", "")):
            with self.subTest(name=name, text=text), self.assertRaises(InvalidInput) as caught:
                read(name, text)
            self.assertIn(part, str(caught.exception))
        self.assertTrue(is_catalog("a.PO", None) and is_catalog("a.json", "application/json") and not is_catalog("a.md", "text/markdown"))

    def test_damaged_files_are_read_or_refused(self):
        good = {"a.json": '{"files_one": "{count} file", "files_other": "{n, plural, one {#} other {# x}}", "b": ["<b>x</b>"]}', "a.po": PO, "a.xlf": XLIFF, "b.xlf": XLIFF2, "a.xml": ANDROID,
                "a.strings": '/* x */ "a" = "b\\n"; c = "%1$@";\n', "a.properties": "a=b\\\n c\nd\\:e = \\u0041\n", "a.yaml": "a:\n  b: |\n    c\n  d: [e, f]\n", "a.toml": 'a = "b"\n[c]\nd = "e"\n'}
        chance, read_again, refused = random.Random(4), 0, 0
        for name, text in good.items():
            for _ in range(250):
                data = bytearray(text.encode("utf-8"))
                for _ in range(chance.randint(1, 4)):
                    at = chance.randrange(len(data))
                    data[at:at + chance.randint(0, 3)] = bytes(chance.choice(b"{}[]<>\"'\\/=:#%&;\n\0\xff a1") for _ in range(chance.randint(0, 3)))
                try:
                    found = read(name, bytes(data))
                except InvalidInput:
                    refused += 1
                    continue
                read_again += 1
                compare_catalogs(found, found, ("en", "ar"))
        self.assertGreater(min(read_again, refused), 300)  # Both ways out were taken.


class ExpressionTests(unittest.TestCase):
    def test_expressions_of_every_kind(self):
        for text, wanted in (("Hello {name}", ["name"]), ("{0} of {1}", ["0", "1"]), ("{} of {}", ["1", "2"]), ("%s of %d", ["1s", "2d"]), ("%2$@ and %1$ld", ["2@", "1d"]), ("%(name)s", ["name"]), ("%{count} x %<n>d", ["count", "n"]),
                             ("{{ user.name }}", ["user.name"]), ("${total}", ["total"]), ("$t(other.key)", ["other.key"]), ("$NAME$ and $1", ["NAME", "1"]), ("@:other.key", ["other.key"]), ("%1!s! %2", ["1s", "2"]),
                             ("%APPDATA% %COUNT", ["APPDATA", "COUNT"]), ("50% of all, 100%, 5%d", []), ("costs $5.00", []), ("100%% sure", []), ("{price, number, currency}", ["price"])):
            with self.subTest(text):
                self.assertEqual([s.name + s.kind for s in slots(text)], wanted)
        self.assertEqual(bare("&Open {file}... (&O) <b>now</b> &amp; %s"), "Open \ufffc... now & \ufffc")
        self.assertEqual(markup('<a href="x">A</a><br/><0>b</0>'), ["a", "/a", "0", "/0"])

    def test_variants_inside_a_text(self):
        text = "{who, select, admin {You have {n, plural, =0 {no files} one {# file} other {# files}}} other {Nothing}}."
        self.assertEqual([(n, k, list(o)) for n, k, o in choices(text)], [("who", "select", ["admin", "other"]), ("n", "plural", ["=0", "one", "other"])])
        found = spread(Message("k", text, 1))
        self.assertEqual([(m.key, m.text, m.forms) for m in found],
                         [("k[admin]", "You have {n} files.", (("=0", "You have no files."), ("one", "You have {n} file."), ("other", "You have {n} files."))), ("k[other]", "Nothing.", ())])
        for broken in ("{n, plural, one {a}", "{n, plural, one {a} other {b", "{n, plural, }"):
            self.assertEqual(spread(Message("k", broken, 1)), [Message("k", broken, 1)])

    def test_plural_rules(self):
        self.assertEqual({t: categories(t) for t in ("en", "ar-EG", "pl", "ja", "he", "sl", "unknown")},
                         {"en": ("one", "other"), "ar-EG": ("zero", "one", "two", "few", "many", "other"), "pl": ("one", "few", "many", "other"), "ja": ("other",), "he": ("one", "two", "other"), "sl": ("one", "two", "few", "other"), "unknown": ("one", "other")})


class ComparisonTests(unittest.TestCase):
    def found(self, original: dict | str, version: dict | str, **more) -> list[str]:
        return told(catalogs({"original": original, "version": version, **more}))

    def test_labelled_set(self):
        self.assertEqual(differences("catalogs.toml", catalogs), ([], 32, 30))

    def test_second_labelled_set(self):
        self.assertEqual(differences("catalogs-unseen.toml", catalogs), ([], 14, 18))

    def test_many_texts_with_one_defect_are_one_report(self):
        found = self.found({f"k{n:02}": f"Text number {n} is here" for n in range(30)}, {"k00": "النص رقم 0 هنا"})
        self.assertEqual(found, ["Medium missing: 29 of 30 Arabic texts are missing: k01, k02, k03, k04, k05 and 24 more"])

    def test_a_language_without_vocabulary_is_never_called_proven(self):
        found = self.found({"a": "Delete {n} files after 30 days"}, {"a": "Supprimer {n} fichiers après 14 jours"}, to="fr")
        self.assertEqual([x.partition(":")[0] for x in found], ["High value", "open Medium unread"])
        self.assertIn("There is no vocabulary for French", found[1])

    def test_expressions_and_forms(self):
        one = lambda original, version, **more: told(catalogs({"original": original, "version": version, **more}))  # noqa: E731
        self.assertEqual(one({"a": "Hello %1$s, you have mail"}, {"a": "مرحبا %1$d، لديك بريد"}), ["High placeholder: a: the program fills in “%1$s”, the Arabic text expects “%1$d”"])
        self.assertEqual(one({"a": "Delete {n} file"}, {"a": "حذف ملف واحد"}), [])
        self.assertEqual(one({"a": "Delete {n} file"}, {"a": "حذف ملف"}), ["Medium placeholder: a: the Arabic text leaves out “n”"])
        self.assertEqual(one({"a": "Save the file.<br>Close it."}, {"a": "احفظ الملف. أغلقه."}), [])
        self.assertEqual(one({"a": "{n, plural, one {# file} other {# files}}"}, {"a": "{n, plural, =0 {لا ملفات} =1 {ملف واحد} =2 {ملفان} few {# ملفات} many {# ملفًا} other {# ملف}}"}), [])
        file = lambda count, *forms: f'msgid ""\nmsgstr ""\n"Plural-Forms: nplurals={count}; plural=(n!=1);\\n"\n\nmsgid "%d file"\nmsgid_plural "%d files"\n' + "".join(f'msgstr[{n}] "{x}"\n' for n, x in enumerate(forms))  # noqa: E731
        self.assertEqual([x for x in one(file(2, "%d file", "%d files"), file(6, "لا ملفات", "ملف واحد", "ملفان"), file="{lang}.po") if "plural" in x],
                         ["Medium plural: %d file: the Arabic text lacks 6 forms as the file promises, it has 3"])

    def test_an_original_for_one_thing_can_name_the_number(self):
        self.assertEqual(self.found({"a": "%d file", "b": "%s podcast"}, {"a": "ملف واحد", "b": "بودكاست واحد"}), [])
        self.assertEqual(self.found({"a": "Delete %d files"}, {"a": "حذف ملف واحد"}), ["Medium placeholder: a: the Arabic text leaves out “%1$d”"])

    def test_formats_can_differ(self):
        left, right = read("en.json", {"files_one": "{{n}} file", "files_other": "{{n}} files", "save": "Save"}, "en"), read("ar.yaml", "files:\n  other: '{{n}} ملف'\nsave: حفظ\n")
        points = compare_catalogs(left, right, ("en", "ar"), name="ar.yaml").points
        self.assertEqual([(p.kind, p.severity) for p in points], [("plural", "Medium")])


if __name__ == "__main__":
    unittest.main()
