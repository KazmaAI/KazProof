"""Translations from the project file to decisions, findings, baselines and later changes."""
from __future__ import annotations

import json
from pathlib import Path
import random
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests")]
from kazproof.domain.errors import InvalidInput
from kazproof.domain.wire import plain
from kazproof.project import load_project
from kazproof.sources import files
from kazproof.storage.store import Store
from support import archive, old, reference
from support.project import ProjectCase, source_toml

TRANSLATION = '''
[[translations]]
id = "help"
source = "docs"
pages = [{from = "{lang}/{page}.md", to = "{lang}/{page}.md"}]
catalogs = [{from = "i18n/{lang}.json", to = "i18n/{lang}.json"}]
labels = [{source = "docs", path = "i18n/{lang}.json"}]
'''
LOCALES = '[sources.locales]\nen = ["en/**", "i18n/en.json"]\nar = ["ar/**", "i18n/ar.json"]'
EN = "# Delete records\n\nOnly administrators can delete records.\n\nRecords are kept for 30 days.\n\nClick **Save**.\n"
AR = "# حذف السجلات\n\nيمكن للمسؤولين فقط حذف السجلات.\n\nتُحفظ السجلات لمدة 30 يومًا.\n\nانقر على **حفظ**.\n"


class TranslationCase(ProjectCase):
    """A small help in two languages with the texts of its program."""

    def setUp(self):
        super().setUp()
        self.describe()
        self.write("docs/en/delete.md", EN)
        self.write("docs/ar/delete.md", AR)
        self.write("docs/en/start.md", "# Start\n\nOpen the list.\n")
        self.write("docs/ar/start.md", "# البداية\n\nافتح القائمة.\n")
        self.texts({"save": "Save", "left": "{count} records left"}, {"save": "حفظ", "left": "بقي {count} من السجلات"})
        self.cli("init", self.config)

    def describe(self, translation: str = TRANSLATION, more: str = "") -> None:
        self.configure(source_toml("docs", extra=LOCALES), rules=translation + more)

    def texts(self, original: dict, version: dict) -> None:
        for tag, x in (("en", original), ("ar", version)):
            self.write(f"docs/i18n/{tag}.json", json.dumps(x, ensure_ascii=False))

    def swap(self, path: str, old: str, new: str) -> None:
        text = (self.base / path).read_text(encoding="utf-8")
        self.assertIn(old, text)
        self.write(path, text.replace(old, new))

    def findings(self) -> dict[str, tuple[str, str, str]]:
        """Status, severity and owner by the type of the finding."""
        with Store.open(load_project(self.config).state, readonly=True) as store:
            return {f.type: (f.status, f.severity, f.owner) for f in store.heads("finding")}

    def verdicts(self) -> dict[str, str]:
        with Store.open(load_project(self.config).state, readonly=True) as store:
            places = {o.id: o for o in store.heads("occurrence") if o.method == "translation" and o.state != "removed"}
            return {places[i].path: d.verdict for d in store.heads("decision") if (i := d.occurrence.partition("@")[0]) in places}

    def claim(self, verdict: str) -> str:
        with Store.open(load_project(self.config).state, readonly=True) as store:
            return next(d for d in store.heads("decision") if d.verdict == verdict).occurrence.partition("@")[0]


class AuditTests(TranslationCase):
    def test_right_versions_are_clean_and_ask_nobody(self):
        report = self.run_json("audit", self.config)
        self.assertEqual((report["result"]["state"]["versions"], self.findings()), ({"supported": 3}, {}))
        self.assertRegex(self.cli("audit", self.config), r"translations as the original +3")

    def test_a_difference_is_a_finding_for_the_translator(self):
        self.swap("docs/ar/delete.md", "30", "14")
        self.swap("docs/ar/delete.md", "فقط ", "")
        self.cli("audit", self.config, code=1)
        self.assertEqual(self.findings(), {"translation/value": ("open", "High", "translation"), "translation/scope": ("open", "High", "translation")})
        text = self.cli("explain", self.config, self.claim("contradicted"))
        self.assertIn("30 days", text)
        self.assertIn("14 days", text)

    def test_life_of_a_finding(self):
        self.swap("docs/ar/delete.md", "30", "14")
        self.cli("audit", self.config, code=1)
        self.swap("docs/ar/delete.md", "14", "30")
        self.cli("watch", self.config)
        self.assertEqual(self.findings()["translation/value"][0], "awaiting_verification", "a correction is never its own proof")
        self.swap("docs/ar/delete.md", "30", "14")
        self.cli("watch", self.config, code=1)
        self.assertEqual(self.findings()["translation/value"][0], "open")

    def test_pages_that_appear_and_disappear(self):
        (self.base / "docs/ar/start.md").unlink()
        self.write("docs/ar/old.md", "# قديم\n\nنص.\n")
        self.cli("audit", self.config, code=1)
        self.assertEqual({k: v[:2] for k, v in self.findings().items()}, {"translation/page": ("open", "Medium"), "translation/origin": ("open", "Low")})
        self.write("docs/ar/start.md", "# البداية\n\nافتح القائمة.\n")
        (self.base / "docs/ar/old.md").unlink()
        self.cli("watch", self.config)
        self.assertEqual({v[0] for v in self.findings().values()}, {"awaiting_verification"})
        (self.base / "docs/en/start.md").unlink()
        self.cli("watch", self.config, code=1)
        self.assertEqual(self.verdicts(), {"ar/delete.md": "supported", "ar/start.md": "contradicted", "i18n/ar.json": "supported"})

    def test_a_program_without_texts_in_a_language_shows_those_of_the_declared_fallback(self):
        (self.base / "docs/i18n/ar.json").unlink()
        pages = TRANSLATION.replace('catalogs = [{from = "i18n/{lang}.json", to = "i18n/{lang}.json"}]\n', "")
        self.describe(pages)
        text = self.cli("translations", self.config, code=3)
        self.assertIn("ar.json was not read (absent)", text)
        self.describe(pages + 'fallback = {ar = "en"}\n')
        self.assertIn("The program shows “Save”, which this passage does not name", self.cli("translations", self.config, code=1))
        self.cli("audit", self.config, code=1)
        self.swap("docs/ar/delete.md", "حفظ", "Save")
        self.cli("watch", self.config)
        self.assertEqual(self.verdicts()["ar/delete.md"], "supported")
        self.write("docs/i18n/ar.json", '{"save": "حفظ"}')
        self.assertIn("The program calls “Save” “حفظ”", self.cli("watch", self.config, code=1))

    def test_a_changed_original_asks_for_a_new_translation(self):
        self.cli("audit", self.config)
        self.swap("docs/en/delete.md", "kept for 30 days", "kept for 30 days in the archive")
        self.cli("watch", self.config, code=1)
        self.assertEqual((self.verdicts()["ar/delete.md"], self.findings()), ("insufficient", {}), "nobody knows whether it matters, so it is a question and no error")
        self.assertIn("did not change since", self.cli("explain", self.config, self.claim("insufficient")))
        self.assertEqual(self.run_json("audit", self.config, code=3)["completeness"], "partial")
        self.swap("docs/ar/delete.md", "30 يومًا", "30 يومًا في الأرشيف")
        self.cli("watch", self.config)
        self.assertEqual(self.verdicts()["ar/delete.md"], "supported")

    def test_an_edit_of_one_version_leaves_the_others_alone(self):
        self.cli("audit", self.config)
        self.swap("docs/ar/start.md", "افتح", "أغلق")
        result = self.run_json("watch", self.config, code=1)["result"]
        self.assertEqual([x["place"].partition(":")[0] for x in result["direct"]], ["ar/start.md"])
        self.swap("docs/i18n/ar.json", "حفظ", "تخزين")
        result = self.run_json("watch", self.config, code=1)["result"]
        self.assertEqual({x["place"].partition(":")[0] for x in result["direct"]}, {"ar/delete.md"}, "the page names a button that is called differently now")
        self.assertEqual(self.findings()["translation/label"][:2], ("open", "Medium"))

    def test_an_unreadable_version_is_no_proof_and_keeps_its_finding(self):
        self.swap("docs/ar/delete.md", "30", "14")
        self.cli("audit", self.config, code=1)
        self.write("docs/ar/delete.md", b"\0\1\2" * 10)
        self.cli("watch", self.config, code=1)
        self.assertEqual((self.findings()["translation/value"][0], self.verdicts()["ar/delete.md"]), ("open", "insufficient"))
        self.write("docs/ar/delete.md", AR)
        self.cli("watch", self.config)
        self.assertEqual(self.findings()["translation/value"][0], "awaiting_verification")

    def test_what_could_not_be_compared_waits_for_a_person(self):
        self.write("docs/ar/delete.md", b"\0\1\2" * 10)
        self.cli("audit", self.config, code=3)
        waiting = [x for x in self.run_json("review", "list", self.config, code=None)["result"]["items"] if x["kind"] == "uncertain"]
        self.assertEqual([(x["place"].rpartition("ar/")[2], x["question"]) for x in waiting], [("delete.md", "translation")])
        self.cli("review", "decide", self.config, waiting[0]["occurrence"], "--verdict", "insufficient", "--reason", "The file is damaged", "--actor", "reader-1")
        self.assertEqual([x for x in self.run_json("review", "list", self.config, code=None)["result"]["items"] if x["kind"] == "uncertain"], [], "a person has answered, although the answer is that nobody can know")
        self.cli("review", "decide", self.config, waiting[0]["occurrence"], "--verdict", "supported", "--reason", "Read by a native speaker", "--actor", "reader-1")
        self.assertEqual([x for x in self.run_json("review", "list", self.config, code=None)["result"]["items"] if x["kind"] == "uncertain"], [])

    def test_a_declared_difference_stays_visible(self):
        self.write("docs/en/delete.md", EN + "\n## Local law\n\nAn office answers within 5 days.\n")
        self.cli("audit", self.config, code=1)
        self.describe(more='exceptions = [{id = "law", reason = "Another law applies there", headings = ["Local law"]}, {id = "spare", reason = "Not needed", texts = ["Nothing*"]}]\n')
        report = self.run_json("watch", self.config)["result"]
        self.assertEqual(([(x["kind"], x["fields"]) for x in report["policy"]], self.verdicts()["ar/delete.md"]), ([("translation", ["exceptions"])], "supported"))
        text = self.cli("translations", self.config)
        self.assertIn("law. Another law applies there", text)
        self.assertIn("exception spare (covers_nothing)", text)
        self.describe(more='exceptions = [{id = "all", reason = "x", kinds = ["value"]}]\n')
        self.cli("watch", self.config, code=1)
        self.assertEqual(self.verdicts()["ar/delete.md"], "contradicted", "a missing section is another kind of difference")

    def test_removing_the_translation_from_the_project_withdraws_its_answers(self):
        self.swap("docs/ar/delete.md", "30", "14")
        self.cli("audit", self.config, code=1)
        self.describe("")
        report = self.run_json("watch", self.config, code=3)  # Nothing is left that could be examined.
        self.assertEqual((report["result"]["standing"]["versions"], self.findings()["translation/value"][0]), ({}, "uncompared"), "nobody corrected anything")
        self.assertIn("1 finding no longer compared", self.cli("watch", self.config, code=None))
        self.assertEqual(self.run_json("status", self.config, code=None)["result"]["waiting"]["uncompared"], 1)
        self.assertEqual(self.run_json("review", "search", self.config, "--state", "uncompared", code=None)["result"]["found"], 1)
        self.assertRegex(self.cli("status", self.config, code=None), r"no longer compared +1\n")
        self.describe()
        self.cli("watch", self.config, code=1)
        self.assertEqual(self.findings()["translation/value"][0], "open")

    def test_a_person_confirms_each_version_if_the_project_asks_for_it(self):
        self.describe(more="review = true\n")
        report = self.run_json("audit", self.config, code=3)
        self.assertEqual(report["result"]["state"]["versions"], {"insufficient": 3})
        with Store.open(load_project(self.config).state, readonly=True) as store:
            places = {o.path: o.id for o in store.heads("occurrence") if o.method == "translation"}
        for path in sorted(places):
            self.cli("review", "decide", self.config, places[path], "--verdict", "supported", "--reason", "Read by a native speaker", "--actor", "reader-1")
        self.assertEqual(self.run_json("watch", self.config)["result"]["standing"]["versions"], {"supported": 3})
        self.swap("docs/ar/start.md", "افتح القائمة", "افتح هذه القائمة")
        self.cli("watch", self.config, code=1)
        self.assertEqual(self.verdicts(), {"ar/delete.md": "supported", "ar/start.md": "insufficient", "i18n/ar.json": "supported"}, "the confirmation was for another text")

    def test_a_second_pair_of_folders_joins_later(self):
        """The first comparison kept a summary of the earlier contents of its own sources only."""
        self.cli("audit", self.config)
        self.write("more/en/plans.md", EN)
        self.write("more/ar/plans.md", AR.replace("30", "14"))
        self.configure(source_toml("docs", extra=LOCALES), source_toml("more", extra='[sources.locales]\nen = ["en/**"]\nar = ["ar/**"]'),
                       rules=TRANSLATION + '\n[[translations]]\nid = "more"\nsource = "more"\npages = [{from = "{lang}/{page}.md", to = "{lang}/{page}.md"}]\n')
        for command in ("watch", "audit", "translations"):
            with self.subTest(command):
                self.cli(command, self.config, code=1)
        self.assertEqual((self.verdicts()["ar/plans.md"], self.verdicts()["ar/delete.md"]), ("contradicted", "supported"))
        with Store.open(load_project(self.config).state, readonly=True) as store:
            kept = plain(next(x for x in reversed(store.runs()) if x.operation == "pair").stats["past"])
            self.assertEqual(set(kept), {"source:docs", "source:more"})
            path = store.blobs.path(kept["source:more"])
        path.write_bytes(path.read_bytes() + b" ")  # Damage is still told.
        self.write("more/ar/plans.md", AR)
        self.assertIn("altered on disk", self.cli("watch", self.config, code=2) + self.stderr)

    def test_an_answer_about_one_difference_leaves_the_others(self):
        """Two differences on one page. One of them is right, and somebody says so."""
        self.swap("docs/ar/delete.md", "30", "14")
        self.swap("docs/ar/delete.md", "فقط ", "")
        self.cli("audit", self.config, code=1)
        with Store.open(load_project(self.config).state, readonly=True) as store:
            found = {f.type.partition("/")[2]: f.id for f in store.heads("finding")}
        said = self.cli("review", "decide", self.config, found["scope"], "--verdict", "supported", "--reason", "The next line says it", "--actor", "Rana")
        self.assertIn("1 difference left", said)
        self.assertEqual((self.findings()["translation/scope"][0], self.findings()["translation/value"][0], self.verdicts()["ar/delete.md"]), ("awaiting_verification", "open", "contradicted"))
        self.cli("review", "withdraw", self.config, found["scope"], "--reason", "x", "--actor", "Rana", code=2)  # It takes another person.
        self.cli("review", "withdraw", self.config, found["scope"], "--reason", "I agree", "--actor", "Kim")
        self.cli("review", "withdraw", self.config, found["value"], "--reason", "x", "--actor", "Kim", code=2)
        self.swap("docs/ar/delete.md", "14", "21")  # The answer holds, because this difference is the same.
        self.cli("watch", self.config, code=1)
        self.assertEqual((self.findings()["translation/scope"][0], self.verdicts()["ar/delete.md"]), ("withdrawn", "contradicted"))
        with Store.open(load_project(self.config).state, readonly=True) as store:
            now = next(f.id for f in store.heads("finding") if f.type == "translation/value" and f.status == "open")
        self.cli("review", "decide", self.config, now, "--verdict", "supported", "--reason", "Another rule holds there", "--actor", "Rana")
        self.assertEqual(self.verdicts()["ar/delete.md"], "supported", "nothing is left")
        self.swap("docs/ar/delete.md", "انقر على **حفظ**", "انقر على **إغلاق**")
        self.cli("watch", self.config, code=1)
        self.assertEqual((self.verdicts()["ar/delete.md"], self.findings()["translation/label"][0]), ("contradicted", "open"), "a new difference is told")

    def test_two_differences_in_one_sentence_are_two_findings(self):
        self.write("docs/en/camp.md", "# Camp\n\nBreakfast is at 7:00 and dinner is at 19:00.\n")
        self.write("docs/ar/camp.md", "# المخيم\n\nالفطور في 7:30 والعشاء في 20:00.\n")
        self.cli("audit", self.config, code=1)
        with Store.open(load_project(self.config).state, readonly=True) as store:
            found = {f.title.rpartition("“")[2]: f.id for f in store.heads("finding") if "Breakfast" in f.title}
        self.assertEqual(sorted(found), ["07:30”", "20:00”"])
        self.assertIn("1 difference left", self.cli("review", "decide", self.config, found["07:30”"], "--verdict", "supported", "--reason", "The kitchen says so", "--actor", "Rana"))
        with Store.open(load_project(self.config).state, readonly=True) as store:
            self.assertEqual([store.get(found[x]).status for x in ("07:30”", "20:00”")], ["awaiting_verification", "open"])

    def test_other_answers_about_one_difference(self):
        self.swap("docs/ar/delete.md", "30", "14")
        self.cli("audit", self.config, code=1)
        with Store.open(load_project(self.config).state, readonly=True) as store:
            ident, = store.ids("finding")
        for verdict, status in (("contradicted", "open"), ("insufficient", "open"), ("supported", "awaiting_verification"), ("contradicted", "open")):
            with self.subTest(verdict):
                self.cli("review", "decide", self.config, ident, "--verdict", verdict, "--reason", "Read both", "--actor", "Rana")
                self.assertEqual(self.findings()["translation/value"][0], status)
        self.swap("docs/ar/delete.md", "فقط ", "")
        self.cli("watch", self.config, code=1)
        self.assertIn("It answers 2 differences of these pages at once", self.cli("review", "decide", self.config, self.claim("contradicted"), "--verdict", "supported", "--reason", "Read both", "--actor", "Rana"))
        self.assertEqual(self.verdicts()["ar/delete.md"], "supported")

    def test_versions_are_never_captured_before_their_originals(self):
        """Otherwise an edit between both captures would look as if the version were older."""
        self.configure(source_toml("arabic", role="translation", extra='[sources.locales]\nar = ["**"]'), source_toml("docs", extra=LOCALES),
                       rules='\n[[translations]]\nid = "help"\nsource = "docs"\nversions = "arabic"\npages = [{from = "en/{page}.md", to = "{page}.md"}]\n')
        for name in ("delete", "start"):
            self.write(f"arabic/{name}.md", (self.base / f"docs/ar/{name}.md").read_bytes())
        self.cli("audit", self.config)
        with Store.open(load_project(self.config).state, readonly=True) as store:
            self.assertLess(store.captures("source:docs")[-1][1], store.captures("source:arabic")[-1][1])
        self.assertEqual(self.verdicts(), {"delete.md": "supported", "start.md": "supported"})


class FolderTests(ProjectCase):
    """English and Arabic lie in two folders with the same names in them."""

    def setUp(self):
        super().setUp()
        self.configure(source_toml("english"), source_toml("arabic", extra='language = "ar"'), rules='\n[[translations]]\nid = "help"\nsource = "english"\nversions = "arabic"\npages = [{from = "{page}.md", to = "{page}.md"}]\n')
        self.write("english/guide/delete.md", EN)
        self.write("arabic/guide/delete.md", AR.replace("30", "14"))
        self.write("english/start.md", "# Start\n\nOpen the list.\n")
        self.write("arabic/more.md", "# المزيد\n\nافتح القائمة.\n")
        self.cli("init", self.config)

    def test_the_same_names_in_two_folders(self):
        found = self.run_json("audit", self.config, code=1)["result"]["state"]
        self.assertEqual(found["versions"], {"contradicted": 3})
        rows = {(x["page"], x["address"]): x["status"] for x in self.run_json("translations", self.config, code=1)["result"]["versions"]}
        self.assertEqual(rows, {("arabic/guide/delete.md", "guide/delete.md"): "different", ("arabic/start.md", "start.md"): "different", ("arabic/more.md", "more.md"): "different"})
        self.write("arabic/guide/delete.md", AR)
        self.write("arabic/start.md", "# البداية\n\nافتح القائمة.\n")
        (self.base / "arabic/more.md").unlink()
        self.assertEqual(self.run_json("audit", self.config, code=None)["result"]["state"]["versions"], {"supported": 2})

    def test_an_original_that_cannot_be_read_is_not_gone(self):
        self.cli("audit", self.config, code=1)

        def refuse(path, limit, read=files._read):
            if Path(path).parts[-3:] == ("english", "guide", "delete.md"):
                raise PermissionError(13, "Permission denied")
            return read(path, limit)
        with patch.object(files, "_read", refuse):
            self.cli("audit", self.config, code=None)
        with Store.open(load_project(self.config).state, readonly=True) as store:
            page, = (o for o in store.heads("occurrence", method="translation") if o.path == "guide/delete.md")
            self.assertEqual((page.state, store.find(next(d for d in store.heads("decision") if d.occurrence.startswith(page.id)).id).verdict), ("current", "insufficient"))


class SettledTests(ProjectCase):
    """A difference between two languages blames neither page. A document that decides can tell which one is right."""

    def setUp(self):
        super().setUp()
        self.configure(source_toml("rules", role="obligation", extra='approval = "approved"\nreaders = ["board"]'), source_toml("docs", extra='[sources.locales]\nar = ["ar/**"]'),
                       rules='\n[[rules]]\nid = "r"\nquestion = "obligation"\nwithin = "all"\nauthority = ["rules"]\ntargets = ["docs"]\nrequire_approval = true\n\n[[translations]]\nid = "help"\nsource = "docs"\npages = [{from = "en/{page}.md", to = "ar/{page}.md"}]\n')
        self.cli("init", self.config)

    def say(self, english: int, arabic: int, rule: int | None) -> None:
        self.write("docs/en/a.md", f"# Loans\n\nRecords are kept for {english} days.\n")
        self.write("docs/ar/a.md", f"# السجلات\n\nتُحفظ السجلات لمدة {arabic} يومًا.\n")
        self.write("rules/r.md", "# Rules\n\n" + ("The doors are blue.\n" if rule is None else f"Records are kept for {rule} days.\n"))

    def found(self):
        self.cli("compare", self.config, code=None)
        self.cli("audit", self.config, "--no-snapshot", code=None)
        with Store.open(load_project(self.config).state, readonly=True) as store:
            return next(f for f in store.heads("finding") if f.type == "translation/value")

    def test_which_page_is_right(self):
        for (english, arabic, rule), (right, told, owner) in (((30, 14, 30), ("original", "Correct docs/ar/a.md. docs/en/a.md says the same as rules/r.md:3, which decides.", "translation")), ((30, 14, 14), ("version", "Correct docs/en/a.md. docs/ar/a.md says the same as rules/r.md:3, which decides.", "docs")),
                                                              ((30, 14, 60), ("neither", "Correct both pages. Neither says the same as rules/r.md:3, which decides.", "translation")), ((30, 14, None), (None, "", "translation"))):
            with self.subTest(english=english, arabic=arabic, rule=rule):
                self.say(english, arabic, rule)
                found = self.found()
                self.assertEqual(((found.extra.get("deciding") or {}).get("right"), found.suggested_fix, found.owner), (right, told, owner))
                self.assertNotIn("Correct the version", self.cli("inbox", self.config, code=None) + self.cli("group", "list", self.config, code=None))
                shown = self.run_json("review", "show", self.config, found.id, code=None)["result"]
                self.assertEqual((shown["deciding"]["right"] or None, [s["language"] for s in shown["sides"]]), (right, ["ar", "en"]))
                self.assertEqual(told in self.cli("translations", self.config, "--no-snapshot", code=1), True)
                self.assertEqual(self.found().rev, found.rev, "nothing new, nothing written")

    def test_agreement_about_something_else_settles_nothing(self):
        """A document that decides has to speak of the very thing in which both languages differ."""
        for name, rule, english, arabic, told in (
                ("a second amount in the sentence", "A ticket costs 12 EUR.", "A ticket costs 12 EUR and is valid for 3 days.", "تبلغ تكلفة التذكرة 12 يورو وهي صالحة لمدة 5 أيام.", ""),
                ("a number behind it", "Records are kept for 30 days.", "Records are kept for 30 days in office 4.", "تُحفظ السجلات لمدة 30 يومًا في المكتب 7.", ""),
                ("only one language says more", "A ticket costs 12 EUR.", "A ticket costs 12 EUR.", "تبلغ تكلفة التذكرة 12 يورو وهي صالحة لمدة 5 أيام.", ""),
                ("another sentence with these words", "The fee is 12 EUR.", "The fee is 12 EUR. If you lose the key of the locker, the fee is 12 EUR.", "الرسوم 12 يورو. إذا فقدت مفتاح الخزانة فإن الرسوم 15 يورو.", ""),
                ("the first amount itself", "A ticket costs 12 EUR.", "A ticket costs 12 EUR and is valid for 3 days.", "تبلغ تكلفة التذكرة 14 يورو وهي صالحة لمدة 3 أيام.", "Correct docs/ar/a.md. docs/en/a.md says the same as rules/r.md:3, which decides."),
                ("the page in the language of the rule speaks of something else", "Tickets cost 12 EUR.", "Tickets cost 12 EUR. Parking and breakfast with tickets cost 15 EUR.", "تكلف التذاكر 12 يورو. يكلف الموقف والفطور مع التذاكر 12 يورو.", ""),
                ("words that nobody translated", "A berth costs 45 EUR per night.", "A berth costs 55 EUR per night.", "تبلغ تكلفة الرصيف 45 يورو لكل ليلة.", "Correct docs/en/a.md. docs/ar/a.md says the same as rules/r.md:3, which decides."),
                ("the amount fits and the time does not", "A berth costs 45 EUR per month.", "A berth costs 55 EUR per month.", "تبلغ تكلفة الرصيف 45 يورو في الأسبوع.", "docs/en/a.md does not say the same as rules/r.md:3, which decides. Look at both pages."),
                ("both amounts differ", "A berth costs 45 EUR per night.", "A berth costs 55 EUR per night for 3 people.", "تبلغ تكلفة الرصيف 45 يورو لكل ليلة لعدد 5 أشخاص.", "docs/en/a.md does not say the same as rules/r.md:3, which decides. Look at both pages."),
                ("a denial", "Pets are not allowed in the cabins.", "Pets are not allowed in the cabins.", "يُسمح بالحيوانات الأليفة في الكبائن.", "Correct docs/ar/a.md. docs/en/a.md says the same as rules/r.md:3, which decides.")):
            with self.subTest(name):
                self.write("docs/en/a.md", f"# Page\n\n{english}\n")
                self.write("docs/ar/a.md", f"# صفحة\n\n{arabic}\n")
                self.write("rules/r.md", f"# Rules\n\n{rule}\n")
                self.cli("compare", self.config, code=None)
                self.cli("audit", self.config, "--no-snapshot", code=None)
                with Store.open(load_project(self.config).state, readonly=True) as store:
                    found = [f for f in store.heads("finding") if f.type.startswith("translation/") and f.status == "open"]
                self.assertEqual([f.suggested_fix for f in found], [told] * (2 if name == "both amounts differ" else 1), [f.title for f in found])  # Each difference is its own finding.
                self.assertEqual("which decides" in self.cli("translations", self.config, "--no-snapshot", code=1), bool(told))

    def test_a_page_is_only_blamed_for_what_both_pages_state(self):
        """If one of them only seems to lack something, if words tell the difference, or if the rule has several values, a person has to look at both."""
        look = "docs/en/a.md says the same as rules/r.md:3, which decides. Look at both pages."
        for name, rule, english, arabic, told in (
                ("a value that one page lacks", "Records are kept for 30 days.", "Records are kept for 30 days.", "تُحفظ السجلات.", look),
                ("both state it", "Records are kept for 30 days.", "Records are kept for 30 days.", "تُحفظ السجلات لمدة 14 يومًا.", "Correct docs/ar/a.md. docs/en/a.md says the same as rules/r.md:3, which decides."),
                ("a restriction", "Only administrators can delete records.", "Only administrators can delete records.", "يمكن للمسؤولين حذف السجلات.", look),
                ("a rule with two prices", "Extra seats cost 24 EUR or 40 EUR.", "Extra seats cost 4 EUR.", "تكلف المقاعد الإضافية 3 يورو.", ""),
                ("a rule about something else", "The Team plan costs 24 dollars per month.", "In the Team plan every additional person costs 4 dollars per month.", "في باقة الفريق يكلف كل شخص إضافي 3 دولارات شهريًا.", ""),
                ("a number in words", "A group has at most two leaders.", "A group has at most three leaders.", "للمجموعة قائدان على الأكثر.", None)):
            with self.subTest(name):
                self.write("docs/en/a.md", f"# Page\n\n{english}\n")
                self.write("docs/ar/a.md", f"# صفحة\n\n{arabic}\n")
                self.write("rules/r.md", f"# Rules\n\n{rule}\n")
                self.cli("compare", self.config, code=None)
                self.cli("audit", self.config, "--no-snapshot", code=None)
                with Store.open(load_project(self.config).state, readonly=True) as store:
                    found = [f for f in store.heads("finding") if f.type.startswith("translation/") and f.status == "open"]
                if told is None:
                    self.assertFalse(any("Correct docs/ar" in f.suggested_fix for f in found), [f.suggested_fix for f in found])
                    continue
                self.assertEqual([f.suggested_fix for f in found], [told], [f.title for f in found])
                self.assertEqual([(f.extra.get("deciding") or {}).get("right", "") for f in found], ["original" if told.startswith("Correct") else ""])

    def test_the_document_that_is_named_is_the_one_that_shows_it(self):
        """Two rules, two documents that decide."""
        self.write("contract/c.md", "# Contract\n\nRecords are kept for 14 days.\n")
        self.config.write_text(self.config.read_text(encoding="utf-8").replace("[[sources]]", source_toml("contract", role="obligation", extra='approval = "approved"').strip() + "\n\n[[sources]]", 1)
                               + '\n[[rules]]\nid = "c"\nquestion = "obligation"\nwithin = "all"\nauthority = ["contract"]\ntargets = ["docs"]\nrequire_approval = true\n', encoding="utf-8")
        self.say(30, 14, 60)
        self.found()
        from kazproof.app import settling
        from kazproof.compare.published import Point
        point = Point("value", "High", "Records are kept for 30 days.", "x", shown="تُحفظ السجلات لمدة 14 يومًا.")
        with Store.open(load_project(self.config).state, readonly=True) as store:
            pairs = {(c.rule, store.get(c.other).path): c.id for c in store.heads("comparison") if c.other}
            real = settling._pairs
            for kept, told in (({("r", "en/a.md"), ("c", "en/a.md"), ("c", "ar/a.md")}, "Correct docs/en/a.md. docs/ar/a.md says the same as contract/c.md:3, which decides."), ({("c", "en/a.md"), ("r", "ar/a.md")}, "docs/en/a.md does not say the same as contract/c.md:3, which decides. Look at both pages.")):
                ids = {pairs[k] for k in kept}
                with patch.object(settling, "_pairs", lambda s, items: [c for c in real(s, items) if c.id in ids]):
                    found = settling.weigh(store, ("source:docs", "en/a.md"), ("source:docs", "ar/a.md"), [point])
                self.assertEqual(settling.sentence(found, "docs/en/a.md", "docs/ar/a.md"), told)

    def test_a_cell_belongs_to_its_row(self):
        """The same words can stand in two rows, and only one of them was compared with what governs."""
        self.write("docs/en/a.md", "# Times\n\n| Thing | Time |\n| --- | --- |\n| Records are kept for | 30 days |\n| Parcels wait for | 30 days |\n")
        self.write("docs/ar/a.md", "# المدد\n\n| الشيء | المدة |\n| --- | --- |\n| تُحفظ السجلات لمدة | 30 يومًا |\n| تنتظر الطرود لمدة | 10 أيام |\n")
        self.write("rules/r.md", "# Rules\n\nRecords are kept for 30 days.\n")
        self.assertEqual(self.found().suggested_fix, "")

    def test_an_earlier_audit_of_the_same_sentence_hides_no_answer(self):
        """What that audit wrote down stands beside what was read here, and it is not a second row with these words."""
        self.write("docs/en/a.md", "# Times\n\n| Thing | Time |\n| --- | --- |\n| Records are kept for | 30 days |\n")
        self.write("docs/ar/a.md", "# المدد\n\n| الشيء | المدة |\n| --- | --- |\n| تُحفظ السجلات لمدة | 14 يومًا |\n")
        self.write("rules/r.md", "# Rules\n\nRecords are kept for 30 days.\n")
        told = self.found().suggested_fix
        self.assertEqual(told, "Correct docs/ar/a.md. docs/en/a.md says the same as rules/r.md:3, which decides.")
        audit = old.write(self.base / "old", [archive.claim("C-1", "en/a.md", 5, "Records are kept for 30 days", "TRUE", ["r.md:3"], "en"), archive.claim("C-2", "ar/a.md", 5, "14 يومًا", "FALSE", ["r.md:3"], "ar")], [dict(id="F-1", claim_id="C-2", severity="High", fix_in="docs", topic="Old", actual="Wrong", suggested_fix="Look")])
        self.cli("import", self.config, audit, "--map", "documents=docs", "--map", "evidence=rules", "--actor", "rana")
        self.assertEqual(self.found().suggested_fix, told)

    def test_what_a_person_said_stays(self):
        self.say(30, 14, 30)
        found = self.found()
        self.cli("review", "triage", self.config, found.id, "--owner", "product", "--reason", "x", "--actor", "rana")
        self.say(30, 14, 14)
        self.assertEqual((self.found().owner, self.found().extra["deciding"]["right"]), ("product", "version"))

    def test_nobody_else_hears_of_the_document_that_decides(self):
        self.say(30, 14, 30)
        self.found()
        told = self.cli("report", self.config, "--as", "guest", "--format", "json", "--output", self.base / "out", code=None)
        self.assertNotIn("rules/", told + "".join(p.read_text(encoding="utf-8") for p in (self.base / "out").iterdir()))
        self.cli("report", self.config, "--format", "json", "--output", self.base / "whole", code=None)
        found, = (f for f in json.loads((self.base / "whole/report.json").read_text(encoding="utf-8"))["findings"] if f["type"] == "translation/value")
        self.assertIn("rules", found["rests_on"], "what hides a part of a report from an audience goes by this")

    def test_a_missing_page_is_no_question_of_right_and_wrong(self):
        self.say(30, 14, 30)
        self.write("docs/en/b.md", "# Doors\n\nThe doors are blue.\n")
        self.found()
        with Store.open(load_project(self.config).state, readonly=True) as store:
            found = {f.type: f.id for f in store.heads("finding")}
        asked = {k: self.run_json("review", "show", self.config, i, code=None)["result"]["deciding"]["asked"] for k, i in found.items()}
        self.assertEqual(asked, {"translation/value": True, "translation/page": False})

    def test_a_button_is_no_question_for_a_rule(self):
        from kazproof.app import settling
        from kazproof.compare.published import Point
        self.say(30, 14, 30)
        self.found()
        with Store.open(load_project(self.config).state, readonly=True) as store:
            pages = (("source:docs", "en/a.md"), ("source:docs", "ar/a.md"))
            point = dict(severity="High", text="Records are kept for 30 days.", told="x", shown="تُحفظ السجلات لمدة 14 يومًا.")
            self.assertEqual([getattr(settling.weigh(store, *pages, [Point(k, **point)]), "right", None) for k in ("value", "label")], ["original", None])


class CommandTests(TranslationCase):
    def test_versions_now(self):
        self.swap("docs/ar/delete.md", "30", "14")
        text = self.cli("translations", self.config, code=1)
        self.assertIn("2 versions translated, 1 version different", text)
        self.assertIn("High  docs/ar/delete.md:5", text)
        self.assertEqual(self.findings(), {}, "only audit and watch keep findings")
        self.assertEqual(self.run_json("translations", self.config, "--language", "ar", "--translation", "help", "--no-snapshot", code=1)["result"]["totals"], {"translated": 2, "different": 1})
        self.cli("translations", self.config, "--language", "fr", code=2)
        self.assertIn("no translation into fr, the project has ar", self.stderr)
        self.cli("translations", self.config, "--translation", "x", code=2)
        self.describe("")
        self.cli("translations", self.config, code=2)
        self.assertIn("add one with [[translations]]", self.stderr)

    def test_what_was_not_captured_is_incomplete(self):
        self.assertEqual(self.run_json("translations", self.config, "--no-snapshot", code=3)["completeness"], "partial")
        self.describe(TRANSLATION.replace("i18n/{lang}.json", "strings/{lang}.json"))
        report = self.run_json("translations", self.config, code=3)
        self.assertIn(("translation help", "no_catalog"), [(x["subject"], x["reason"]) for x in report["diagnostics"]])

    def test_links_and_classes_belong_to_statements(self):
        self.cli("audit", self.config)
        self.cli("review", "unlink", self.config, self.claim("supported"), "--reason", "x", "--actor", "reader-1", code=2)
        self.assertIn("[[translations", self.stderr)


class BaselineTests(TranslationCase):
    def test_a_baseline_repeats_the_comparison_from_frozen_content(self):
        self.cli("audit", self.config)
        self.swap("docs/en/delete.md", "kept for 30 days", "kept for 30 days in the archive")
        self.swap("docs/ar/start.md", "افتح", "أغلق")
        self.cli("watch", self.config, code=1)
        before = self.verdicts()
        self.cli("baseline", "freeze", self.config)
        self.assertTrue(self.run_json("baseline", "verify", self.config)["result"]["verified"])
        self.swap("docs/en/delete.md", " in the archive", "")
        self.write("docs/ar/start.md", "# البداية\n\nافتح القائمة.\n")
        self.cli("watch", self.config)
        self.assertNotEqual(self.verdicts(), before)
        self.assertTrue(self.run_json("baseline", "verify", self.config)["result"]["verified"])


class ConfigurationTests(TranslationCase):
    def test_wrong_descriptions_are_refused(self):
        def refused(old: str, new: str, message: str) -> None:
            self.assertIn(old, TRANSLATION)
            self.describe(TRANSLATION.replace(old, new))
            with self.subTest(new=new), self.assertRaisesRegex(InvalidInput, message):
                load_project(self.config)
        labels = 'labels = [{source = "docs", path = "i18n/{lang}.json"}]'
        refused('source = "docs"\npages', 'source = "other"\npages', r"translations\[0\].source unknown source")
        refused('source = "docs"\npages', 'source = "docs"\nversions = "other"\npages', "versions unknown source")
        refused('to = "{lang}/{page}.md"', 'to = "{lang}/{name}.md"', "uses {name} on one side only")
        refused('from = "{lang}/{page}.md", to = "{lang}/{page}.md"', 'from = "{page}.md", to = "{page}.md"', "names the same file twice")
        refused('to = "{lang}/{page}.md"', 'to = "../{lang}/{page}.md"', "to")
        for new, message in (('original = "de"', "original expected one of en, ar"), ('languages = ["de"]', "languages"), ('languages = ["en"]', "languages"), ('names = {ar = "x", en = "x"}', "two languages the same name"),
                             ('fallback = {ar = "ar"}', "fallback.ar expected another language"), ('fallback = {ar = "de"}', "fallback.ar"), ('labels = [{source = "x", path = "{lang}.json"}]', "unknown source"),
                             ('labels = [{source = "docs", path = "a.json"}]', "expected {lang}"), ('labels = [{source = "docs", path = "{version}/{lang}.json"}]', "version"), ('review = "yes"', "review expected boolean"),
                             ('base = "help"', "base expected a path"), ('content = "main >"', "content"), ('color = "red"', "color"), ('exceptions = [{id = "x", reason = "y"}]', "does not cover everything"),
                             ('exceptions = [{id = "x", reason = " ", texts = ["a"]}]', "the reason why"), ('exceptions = [{id = "x", reason = "y", kinds = ["vibe"]}]', "has no kind vibe"),
                             ('exceptions = [{id = "x", reason = "y", kinds = ["scope"]}, {id = "X", reason = "y", kinds = ["scope"]}]', "duplicate identifier"),
                             ('exceptions = [{id = "x", reason = "y", kinds = ["scope"], languages = ["de"]}]', "languages")):
            refused(labels, new, message)
        self.describe("\n[[translations]]\nid = \"help\"\nsource = \"docs\"\n")
        with self.assertRaisesRegex(InvalidInput, "expected pages or catalogs"):
            load_project(self.config)
        self.describe(TRANSLATION + TRANSLATION)
        with self.assertRaisesRegex(InvalidInput, "duplicate"):
            load_project(self.config)

    def test_defaults(self):
        found = load_project(self.config).translations[0]
        self.assertEqual((found.original, found.versions, found.languages, found.known, found.review, found.base), ("en", "docs", ("ar",), ("ar",), False, "/"))


class World:
    """Edits a help at random and knows by itself which versions are wrong and which ones only have to be looked at."""

    COLORS = {"red": "الأحمر", "green": "الأخضر", "blue": "الأزرق", "black": "الأسود", "yellow": "الأصفر"}

    def __init__(self, seed: int, roots: list[Path]):
        self.random, self.roots = random.Random(seed), roots
        self.pages = {f"p{n}": self.fresh() for n in range(5)}
        self.texts = {f"k{n}": f"Open box {n}" for n in range(4)}
        self.versions = {k: f"افتح الصندوق {v[-1]}" for k, v in self.texts.items()}
        for name in self.pages:
            self.translate(name)
        self.saved = {r: {} for r in roots}
        self.told: dict[str, str] = {}  # last sentence of each version. One that was gone and comes back with it is as old as before
        self.basis: dict[str, str] = {}  # color that the original had when the version got its sentence
        self.save()
        self.captured()

    def fresh(self) -> dict:
        return {"color": self.random.choice([*self.COLORS]), "days": self.random.randint(3, 10), "version": None}

    def translate(self, name: str) -> None:
        self.pages[name]["version"] = {"color": self.pages[name]["color"], "days": self.pages[name]["days"], "only": True}

    def step(self) -> str:
        done = []
        for _ in range(self.random.randint(1, 3)):
            name, edit = self.random.choice(sorted(self.pages)), self.random.choice("color color days translate translate drop only typo add remove sweep key lost extra all".split())
            page = self.pages[name]
            gone, version = page["color"] is None, page["version"]
            if edit in ("color", "days") and not gone:
                page[edit] = self.fresh()[edit]
            elif edit == "translate" and not gone:
                self.translate(name)
            elif edit == "drop" and not gone:
                page["version"] = None
            elif edit == "only" and version:
                version["only"] = not version["only"]
            elif edit == "typo" and version:
                version["days"] = self.random.randint(3, 10)
            elif edit == "add":
                self.pages.setdefault(f"p{self.random.randint(5, 9)}", self.fresh())
            elif edit == "remove" and sum(p["color"] is not None for p in self.pages.values()) > 2:
                if version is None:
                    del self.pages[name]
                else:
                    page["color"] = None
            elif edit == "sweep":
                self.pages = {n: p for n, p in self.pages.items() if p["color"] is not None}
            elif edit == "key":
                key = f"k{self.random.randint(0, 7)}"
                self.texts[key], self.versions[key] = f"Open box {key[1]}", f"افتح الصندوق {key[1]}"
            elif edit == "lost":
                self.versions.pop(self.random.choice(sorted(self.texts)), None)
            elif edit == "extra" and len(self.texts) > 2:
                self.texts.pop(self.random.choice(sorted(self.texts)))
            elif edit == "all":
                for other in self.pages:
                    if self.pages[other]["color"] is not None:
                        self.translate(other)
            done.append(f"{edit} {name}")
        self.save()
        return ", ".join(done)

    def sentence(self, version: dict) -> str:
        return f"يفتح الصندوق {self.COLORS[version['color']]} بعد {version['days']} أيام."

    def captured(self) -> None:
        """Every capture sees the present files, and nothing that happened between two captures."""
        now = {n: self.sentence(p["version"]) for n, p in self.pages.items() if p["version"]}
        for name, text in now.items():
            if self.told.get(name) != text:
                self.basis[name] = self.pages[name]["color"] or ""
        self.told |= now

    def save(self) -> None:
        files = {f"docs/i18n/{tag}.json": json.dumps(x, ensure_ascii=False) for tag, x in (("en", self.texts), ("ar", self.versions))}
        for name, page in self.pages.items():
            if page["color"] is not None:
                files[f"docs/en/{name}.md"] = f"# Page {name}\n\nThe {page['color']} box opens after {page['days']} days.\n\nOnly administrators open box {name}.\n"
            if version := page["version"]:
                files[f"docs/ar/{name}.md"] = f"# صفحة {name}\n\n{self.sentence(version)}\n\nيفتح المسؤولون {'فقط ' if version['only'] else ''}الصندوق {name}.\n"
        for root in self.roots:
            for path in self.saved[root].keys() - files.keys():
                (root / path).unlink()
            for path, text in files.items():
                if self.saved[root].get(path) != text:
                    (root / path).parent.mkdir(parents=True, exist_ok=True)
                    (root / path).write_text(text, encoding="utf-8", newline="\n")
            self.saved[root] = dict(files)

    def expected(self) -> tuple[dict[str, str], set[tuple[str, str]]]:
        """Verdict of every version, and its errors by kind."""
        verdicts, errors = {}, set()
        for name, page in self.pages.items():
            path, version, found, open_ = f"ar/{name}.md", page["version"], [], False
            if page["color"] is None:
                found.append("origin")
            elif version is None:
                found.append("page")
            else:
                found += (["value"] if version["days"] != page["days"] else []) + (["scope"] if not version["only"] else [])
                open_ = self.basis[name] != page["color"] and version["days"] == page["days"]
            errors |= {(kind, path) for kind in found}
            verdicts[path] = "contradicted" if found else "insufficient" if open_ else "supported"
        found = (["missing"] if self.texts.keys() - self.versions.keys() else []) + (["added"] if self.versions.keys() - self.texts.keys() else [])
        errors |= {(kind, "i18n/ar.json") for kind in found}
        verdicts["i18n/ar.json"] = "contradicted" if found else "supported"
        return verdicts, errors


class OracleTests(ProjectCase):
    """An incremental run and a full run must both find exactly what the test did to the versions."""

    world = World

    def workspace(self, root: Path) -> Path:
        config = root / "project.toml"
        config.write_text('schema = 1\nproject = "sample-help"\nlanguages = ["en", "ar"]\nas_of = "2027-07-02T00:00:00Z"\n' + source_toml("docs", extra=LOCALES) + TRANSLATION.replace('labels = [{source = "docs", path = "i18n/{lang}.json"}]\n', ""), encoding="utf-8")
        self.cli("init", config)
        self.cli("watch", config, code=None)
        return config

    def observed(self, config: Path) -> tuple[dict[str, str], set[tuple[str, str]]]:
        with Store.open(load_project(config).state, readonly=True) as store:
            places = {o.id: o for o in store.heads("occurrence") if o.method == "translation"}
            verdicts = {places[d.occurrence.partition("@")[0]].path: d.verdict for d in store.heads("decision") if places[d.occurrence.partition("@")[0]].state != "removed"}
            errors = {(f.type.partition("/")[2], places[store.get(d).occurrence.partition("@")[0]].path) for f in store.heads("finding") if f.status == "open" for d in f.decisions}
        return verdicts, errors

    def replay(self, seed: int) -> None:
        quick, full = self.base / "quick", self.base / "full"
        world = self.world(seed, [quick, full])
        left, right = self.workspace(quick), self.workspace(full)
        self.assertEqual(self.observed(left), world.expected())
        for step in range(8):
            edits = world.step()
            with self.subTest(step=step, edits=edits):
                if world.random.random() < 0.3:  # A capture that no evaluation sees.
                    world.captured()
                    for config in (left, right):
                        self.cli("snapshot", config, code=None)
                    edits += ", then " + world.step()
                world.captured()
                self.cli("watch", left, code=None)
                other = self.run_json("watch", right, "--full", code=None)
                self.assertEqual([x for x in other["result"]["direct"] if x["unexplained"]], [])
                self.assertEqual(self.observed(left), world.expected(), edits)
                self.assertEqual(reference.state(left), reference.state(right))
        self.assertEqual(self.run_json("watch", left, "--full", code=None)["result"]["direct"], [], "a full recheck repeats nothing")

    def test_history_0(self):
        self.replay(0)

    def test_history_1(self):
        self.replay(1)

    def test_history_2(self):
        self.replay(2)

    def test_history_3(self):
        self.replay(3)


class LockedWorld(World):
    """The same help, of which some files cannot be read at times."""

    def __init__(self, seed: int, roots: list[Path]):
        self.locked: set[str] = set()
        self.seen: dict[str, str] = {}  # color of each original when it was last read
        self.standing: dict[tuple[str, str], set[tuple[str, str]]] = {}  # what was wrong with each statement when it was last checked
        super().__init__(seed, roots)

    def step(self) -> str:
        for _ in range(self.random.randint(0, 2)):
            path = self.random.choice([f"{tag}/{n}.md" for n in sorted(self.pages) for tag in ("en", "ar")] + ["i18n/en.json", "i18n/ar.json"])
            self.locked ^= {path}
        return f"{super().step()} without {sorted(self.locked)}"

    def captured(self) -> None:
        for name, page in self.pages.items():
            if page["color"] is None or f"en/{name}.md" not in self.locked:
                self.seen[name] = page["color"] or ""
            if page["version"] and f"ar/{name}.md" not in self.locked and self.told.get(name) != (sentence := self.sentence(page["version"])):
                self.told[name], self.basis[name] = sentence, self.seen.get(name, "")

    def expected(self) -> tuple[dict[str, str], set[tuple[str, str]]]:
        blind = {f"ar/{n}.md" for n, p in self.pages.items() if p["color"] is not None and f"en/{n}.md" in self.locked or p["version"] and f"ar/{n}.md" in self.locked}
        for name in {path[3:-3] for path in blind}:
            self.basis.setdefault(name, "")
        verdicts, errors = super().expected()
        kinds = {f"ar/{n}.md": "origin" if p["color"] is None else "page" for n, p in self.pages.items()} | {"i18n/ar.json": "catalog"}
        now = {(kinds[p], p): {e for e in errors if e[1] == p} for p in verdicts}
        for path in blind | ({"i18n/ar.json"} if any(x.startswith("i18n") for x in self.locked) else set()):
            name = kinds[path], path
            if name in self.standing:
                verdicts[path], now[name] = "insufficient", self.standing[name]
            else:  # No statement was ever made about it. The gap of the source tells that it was not read.
                del verdicts[path], now[name]
        self.standing = now
        return verdicts, set().union(*now.values())


class LockedOracleTests(OracleTests):
    """What cannot be read is neither right nor wrong nor gone."""

    def setUp(self):
        super().setUp()
        read = files._read

        def refuse(path, limit):
            if any(path.as_posix().endswith(f"/docs/{x}") for x in self.now.locked):
                raise PermissionError(13, "denied")
            return read(path, limit)
        refused = patch.object(files, "_read", refuse)
        refused.start()
        self.addCleanup(refused.stop)

    def world(self, *args) -> LockedWorld:
        self.now = LockedWorld(*args)
        return self.now


if __name__ == "__main__":
    unittest.main()
