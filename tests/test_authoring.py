"""Hand-written claims for a first-time user without historical data."""
from __future__ import annotations

from decimal import Decimal
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests")]

from kazproof.evidence.links import decisions
from kazproof.extract.text import Text, Undecodable
from kazproof.project import load_project
from kazproof.storage.store import Store
from support import archive
from support.project import ProjectCase, source_toml

CLAIMS = '''schema = 1
[[selectors]]
id = "default-days"
source = "product"
path = "settings.toml"
key = "retention.days"
scope = { plan = "basic" }
[[selectors]]
id = "policy-days"
source = "policy"
path = "policy.md"
quote = "Records are kept for 30 days."
dependency = "policy"
[[claims]]
id = "retention"
text = "Retention is 30 days."
subject = "retention.days"
operator = "eq"
value = 30
unit = "day"
questions = ["behavior", "obligation"]
evidence = ["default-days", "policy-days"]
scope = { plan = ["basic"] }
[[claims.occurrences]]
id = "help-en"
source = "help"
path = "guide.md"
[[claims.occurrences]]
source = "help"
path = "guide.ar.md"
language = "ar"
quote = "مدة الاحتفاظ ٣٠ يومًا."
translation_of = "help-en"
'''


class TextTests(unittest.TestCase):
    def test_positions_in_every_supported_encoding(self):
        body = "أول سطر\r\nsecond ü line\rthird\n"
        for encoding, mark in (("utf-8", b""), ("utf-8", b"\xef\xbb\xbf"), ("utf-16-le", b"\xff\xfe"), ("utf-16-be", b"\xfe\xff")):
            data = mark + body.encode(encoding)
            text = Text(data)
            with self.subTest(encoding=encoding, mark=mark):
                self.assertEqual(text.line_count, 3)
                start, end = next(text.find("ü  line"))
                where = text.locate(start, end)
                self.assertEqual((where.start_line, where.end_line), (2, 2))
                self.assertEqual(data[where.start_byte:where.end_byte].decode(encoding), "ü line")
        self.assertEqual(Text(b"").line_count, 1)
        self.assertEqual(Text(b"a\n\n").line_count, 2)
        with self.assertRaises(Undecodable):
            Text(b"ok \xff\xfe bad")

    def test_find_tolerates_layout_but_not_wording(self):
        text = Text("Keep\n  data\u200f for 30 days.\nKeep data for 3 days.\n".encode())
        self.assertEqual(len(list(text.find("Keep data for 30 days."))), 1)
        self.assertEqual(len(list(text.find("keep data for 30 days."))), 0)
        self.assertEqual(len(list(text.find("Keep data"))), 2)
        self.assertEqual(list(text.find("   ")), [])


class AuthoringTests(ProjectCase):
    def setUp(self):
        super().setUp()
        self.write("help/guide.md", "# Guide\nRetention is 30 days.\n")
        self.write("help/guide.ar.md", "# الدليل\nمدة الاحتفاظ ٣٠ يومًا.\n")
        self.write("policy/policy.md", "Records are kept for 30 days.\n")
        self.write("product/settings.toml", "[retention]\ndays = 14\n")
        self.configure(source_toml("help"), source_toml("policy", role="obligation"), source_toml("product", role="behavior"))
        self.cli("init", self.config)
        self.claims = self.write("claims.toml", CLAIMS)

    def store(self):
        store = Store.open(load_project(self.config).state, readonly=True)
        self.addCleanup(store.close)
        return store

    def test_one_policy_and_one_setting_reach_two_occurrences(self):
        self.cli("snapshot", self.config)
        report = self.result("claims", self.config, self.claims)
        self.assertEqual((report["claims"], report["occurrences"], report["selectors"], report["unresolved"]), (1, 2, 2, []))
        store = self.store()
        places = {o.id: o for o in store.heads("occurrence")}
        self.assertEqual(places["occ:retention.2"].translation_of, "occ:help-en")
        self.assertEqual([(o.status, o.locator.start_line) for o in places.values()], [("resolved", 2)] * 2)
        self.assertEqual(sorted((b.selector, b.question) for b in store.referrers("claim:retention", kind="binding")),
                         [("selector:default-days", "behavior"), ("selector:default-days", "obligation"),
                          ("selector:policy-days", "behavior"), ("selector:policy-days", "obligation")])
        self.assertEqual(self.result("claims", self.config, self.claims)["written"], 0)
        self.assertFalse(store.problems())

    def test_a_unit_can_be_written_in_the_words_of_the_language(self):
        self.cli("snapshot", self.config)
        for unit, meant, rev in (("day", "day", 1), ("days", "day", 1), ("Day", "day", 1), ("widgets", "widgets", 2)):
            with self.subTest(unit):
                self.write("claims.toml", CLAIMS.replace('unit = "day"', f'unit = "{unit}"'))
                self.cli("claims", self.config, self.claims)
                with Store.open(load_project(self.config).state, readonly=True) as store:
                    claim = store.get("claim:retention")
                self.assertEqual((claim.predicate.unit, claim.rev), (meant, rev))

    def test_same_shape_as_an_import(self):
        """Both paths produce claims, located occurrences, selectors and bindings that later stages treat alike."""
        self.cli("snapshot", self.config)
        self.cli("claims", self.config, self.claims)
        folder = archive.write_folder(self.base / "audit", archive.build())
        self.cli("import", self.config, folder)
        store = self.store()
        by_origin = {}
        for item in store.heads("occurrence"):
            text = store.get(item.claim).text
            by_origin.setdefault(item.origin.namespace, set()).add((text, item.path, item.locator.start_line, item.language, item.source))
        self.assertIn(("مدة الاحتفاظ ٣٠ يومًا.", "guide.ar.md", 2, "ar", "source:help"), by_origin["sample-audit"])
        self.assertIn(("Retention is 30 days.", "guide.ar.md", 2, "ar", "source:help"), by_origin["authored:claims"])
        self.assertEqual({type(s).__name__ for s in store.heads("selector")}, {"Selector"})

    def test_ambiguous_missing_and_uncaptured_places_stay_unresolved(self):
        report = self.result("claims", self.config, self.claims, code=3)
        self.assertEqual({p["status"] for p in report["unresolved"]}, {"unresolved"})
        self.write("help/guide.md", "Retention is 30 days.\nText\nRetention is 30 days.\n")
        self.write("help/guide.ar.md", "نص آخر\n")
        self.cli("snapshot", self.config)
        report = self.result("claims", self.config, self.claims, code=3)
        self.assertEqual({p["path"]: p["status"] for p in report["unresolved"]}, {"guide.md": "ambiguous", "guide.ar.md": "missing"})
        self.assertIn("1, 3", report["unresolved"][0]["reason"])
        self.claims.write_text(CLAIMS.replace('path = "guide.md"\n', 'path = "guide.md"\nline = 3\n'), encoding="utf-8")
        report = self.result("claims", self.config, self.claims, code=3)
        self.assertEqual([p["path"] for p in report["unresolved"]], ["guide.ar.md"])
        self.assertEqual(self.store().get("occ:help-en").locator.start_line, 3)

    def test_a_sentence_that_nobody_has_found_is_a_question_and_no_finding(self):
        """The claim is wrong, but the page does not say it. As soon as the page does, there is something to correct."""
        text = (self.base / "help/guide.md").read_text(encoding="utf-8")
        self.write("help/guide.md", "Nothing about it.\n")
        self.cli("snapshot", self.config)
        self.cli("claims", self.config, self.claims, code=3)
        self.cli("audit", self.config, code=None)

        def found() -> list[str]:
            return [store.get(d).occurrence.partition("@")[0] for store in [self.store()] for f in store.heads("finding") if f.status == "open" for d in f.decisions]
        self.assertNotIn("occ:help-en", found())
        self.assertIn("contradicted", {d.verdict for d in self.store().heads("decision") if d.occurrence.startswith("occ:help-en@")})
        self.write("help/guide.md", text)
        self.cli("watch", self.config, code=None)
        self.assertIn("occ:help-en", found())

    def test_edits_revise_and_removals_keep_history(self):
        self.cli("snapshot", self.config)
        self.cli("claims", self.config, self.claims)
        changed = CLAIMS.replace("value = 30", "value = 30.5").split("[[claims.occurrences]]")
        self.claims.write_text("[[claims.occurrences]]".join(changed[:2]), encoding="utf-8")
        report = self.result("claims", self.config, self.claims)
        self.assertEqual(report["removed"], ["occ:retention.2"])
        store = self.store()
        self.assertEqual(store.get("claim:retention").predicate.value, Decimal("30.5"))
        self.assertEqual(store.get("occ:help-en").claim, "claim:retention@2")
        self.assertEqual([o.state for o in store.history("occ:retention.2")], ["current", "removed"])

    def test_the_answer_for_a_removed_statement_counts_no_longer(self):
        self.cli("snapshot", self.config)
        self.cli("claims", self.config, self.claims)
        self.cli("audit", self.config, code=None)
        with self.store() as store:
            before = {d.occurrence.partition("@")[0] for d in decisions(store)}
            self.assertIn("occ:retention.2", before)
        self.claims.write_text("[[claims.occurrences]]".join(CLAIMS.split("[[claims.occurrences]]")[:2]), encoding="utf-8")
        self.cli("claims", self.config, self.claims)
        with self.store() as store:
            self.assertEqual({d.occurrence.partition("@")[0] for d in decisions(store)}, before - {"occ:retention.2"})
            self.assertIn("occ:retention.2", {d.occurrence.partition("@")[0] for d in store.heads("decision")})  # It stays in the history.

    def test_evidence_that_the_file_no_longer_names_decides_nothing(self):
        """Its history stays. What a person linked with a command is not in the file and stays linked."""
        def verdicts() -> dict[str, str]:
            self.cli("audit", self.config, code=None)
            return {d.question: d.verdict for d in self.store().heads("decision") if d.occurrence.startswith("occ:help-en@")}
        self.cli("snapshot", self.config)
        self.claims.write_text(CLAIMS.replace('dependency = "policy"\n', "").replace('scope = { plan = "basic" }\n', "").replace('scope = { plan = ["basic"] }\n', ""), encoding="utf-8")
        self.cli("claims", self.config, self.claims)
        self.assertEqual(verdicts(), {"behavior": "contradicted", "obligation": "supported"})
        only = self.claims.read_text(encoding="utf-8").replace('evidence = ["default-days", "policy-days"]', 'evidence = ["policy-days"]')
        self.claims.write_text(only, encoding="utf-8")
        self.cli("claims", self.config, self.claims)
        self.assertEqual({(b.selector, b.role) for b in self.store().referrers("claim:retention", kind="binding")}, {("selector:default-days", "none"), ("selector:policy-days", "decisive")})
        self.assertEqual(verdicts(), {"behavior": "insufficient", "obligation": "supported"})
        self.assertEqual(self.result("claims", self.config, self.claims)["written"], 0)
        self.cli("review", "link", self.config, "claim:retention", "--source", "product", "--path", "settings.toml", "--key", "retention.days", "--question", "behavior", "--reason", "It is the default", "--actor", "sam")
        self.cli("claims", self.config, self.claims)
        self.assertEqual(verdicts(), {"behavior": "contradicted", "obligation": "supported"})

    def test_invalid_files_name_the_field_and_write_nothing(self):
        for old, new, message in [("schema = 1", "schema = 2", "schema"), ('source = "product"', 'source = "absent"', "absent"),
                                  ('evidence = ["default-days"', 'evidence = ["nothing"', "nothing"), ('evidence = ["default-days"', 'evidence = [{ source = "product" }', "unknown selector"),
                                  ('operator = "eq"', 'operator = "roughly"', "claims[0]"), ('operator = "eq"\n', "", "operator"),
                                  ('"behavior", "obligation"', '"truth"', "question"), ('translation_of = "help-en"', 'translation_of = "x"', "x"),
                                  ('id = "policy-days"', 'id = "DEFAULT-days"', "duplicate"), ("unit =", "units =", "units"),
                                  ('path = "guide.md"\n', "", "path"), ("[[claims]]", "[[claims", "TOML"),
                                  ('plan = "basic"', 'planet = "x"', "planet")]:
            with self.subTest(new=new):
                self.claims.write_text(CLAIMS.replace(old, new, 1), encoding="utf-8")
                self.cli("claims", self.config, self.claims, code=2)
                self.assertIn(message, self.stderr)
        self.assertEqual(self.result("workspace", "check", self.config)["records"], {})

    def test_another_origin_cannot_be_taken_over(self):
        self.cli("snapshot", self.config)
        self.cli("claims", self.config, self.claims)
        self.cli("claims", self.config, self.claims, "--name", "second", code=2)
        self.assertIn("authored:claims", self.stderr)


if __name__ == "__main__":
    unittest.main()
