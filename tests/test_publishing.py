"""Sites from the project file to decisions, findings, baselines and later changes."""
from __future__ import annotations

import json
from pathlib import Path
import random
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests")]

from kazproof.domain.errors import InvalidInput
from kazproof.project import load_project
from kazproof.sources import fetch
from kazproof.sources.live import Answer
from kazproof.storage.store import Store
from support import reference
from support.project import ProjectCase, source_toml
from support.site import page

SITE = '''
[[sites]]
id = "help"
source = "docs"
rendered = "site"
strings = ["i18n/{lang}.json"]
own = ["404.html"]
pages = [{from = "{lang}/index.md", to = "{lang}/index.html"}, {from = "{lang}/{page}.md", to = "{lang}/{page}/index.html"}]
'''
WARNING = "Only administrators can delete records. This cannot be undone."
RULE = "@media (max-width: 600px) { .warning { display: none } }"


class SiteCase(ProjectCase):
    """A small help in English and Arabic with its built site."""

    def setUp(self):
        super().setUp()
        self.describe()
        self.write("docs/i18n/en.json", json.dumps({"edit": "Edit this page", "home": "Home"}))
        self.write("docs/i18n/ar.json", json.dumps({"edit": "تعديل هذه الصفحة", "home": "الرئيسية"}, ensure_ascii=False))
        self.write("docs/en/index.md", "# Help\n\nWelcome.\n")
        self.write("docs/en/delete.md", f"# Delete records\n\n:::warning\n{WARNING}\n:::\n\nOpen the list.\n")
        self.write("docs/ar/delete.md", "# حذف السجلات\n\n:::warning\nيمكن للمسؤولين فقط حذف السجلات.\n:::\n\nافتح القائمة.\n")
        self.build("en/index.html", "Help", "<h1>Help</h1><p>Welcome.</p>")
        self.build("en/delete/index.html", "Delete records", f'<h1>Delete records</h1><div class="warning"><p>{WARNING}</p></div><p>Open the list.</p>')
        self.build("ar/delete/index.html", "حذف السجلات", '<h1>حذف السجلات</h1><div class="warning"><p>يمكن للمسؤولين فقط حذف السجلات.</p></div><p>افتح القائمة.</p>', "ar")
        self.write("site/site.css", ".warning { color: red }\n")
        self.write("site/404.html", page("<h1>Page not found</h1>", title="Page not found"))
        self.cli("init", self.config)

    def describe(self, site: str = SITE) -> None:
        self.configure(source_toml("docs", extra='[sources.locales]\nen = ["en/**", "i18n/en.json"]\nar = ["ar/**", "i18n/ar.json"]'),
                       source_toml("site", kind="html", extra='[sources.locales]\nen = ["**"]\nar = ["ar/**"]'), rules=site)

    def build(self, path: str, title: str, body: str, language: str = "en") -> None:
        foot = {"en": "Edit this page", "ar": "تعديل هذه الصفحة"}[language]
        text = page(body, language, title, '<link rel="stylesheet" href="/site.css">').replace("Built with care", foot)
        self.write(f"site/{path}", text.replace(">Home<", ">الرئيسية<" if language == "ar" else ">Home<").replace('href="/ar/"', 'href="/en/"'))

    def replace(self, path: str, old: str, new: str) -> None:
        text = (self.base / path).read_text(encoding="utf-8")
        self.assertIn(old, text)
        self.write(path, text.replace(old, new))

    def findings(self) -> dict[str, tuple[str, str, int]]:
        """Status, severity and number of pages by what the finding says."""
        with Store.open(load_project(self.config).state, readonly=True) as store:
            return {f.actual: (f.status, f.severity, len(f.decisions)) for f in store.heads("finding")}


class SiteAuditTests(SiteCase):
    def test_right_site_is_clean_and_asks_nobody(self):
        report = self.run_json("audit", self.config)
        self.assertEqual(report["result"]["state"]["pages"], {"supported": 3})
        self.assertEqual((report["completeness"], self.findings()), ("complete", {}))
        self.assertIn("3 pages as written", self.cli("site", self.config))
        self.assertEqual(self.run_json("watch", self.config)["result"]["assessed"], 0)

    def test_pages_that_nobody_wrote_are_not_waiting_for_a_reader(self):
        """`own` names them. Nobody read the statements of the written pages yet, so only those keep the check from being complete."""
        self.cli("audit", self.config, code=None)
        told = self.result("status", self.config, code=None)
        self.assertEqual((told["reach"], told["standing"]["waiting_pages"]), ("waiting", 3))

    def test_a_rule_that_hides_warnings_is_one_finding_with_both_languages(self):
        self.cli("audit", self.config)
        self.write("site/site.css", RULE)
        rows = self.run_json("watch", self.config, code=1)["result"]["direct"]
        self.assertEqual([(x["before"], x["after"], x["language"]) for x in rows], [("supported", "contradicted", "ar"), ("supported", "contradicted", "en")])
        self.assertIn("on screens up to 600 px, site.css:1 hides it", rows[1]["reason"])
        (told, state), = self.findings().items()
        self.assertEqual(state, ("open", "High", 2))
        self.write("site/site.css", "\n\n" + RULE)  # The rule moved. It is the same defect.
        self.assertEqual(self.run_json("watch", self.config)["result"]["direct"], [])
        self.assertEqual([(k.partition(",")[2], v) for k, v in self.findings().items()], [(" site.css:3 hides it", ("open", "High", 2))])
        self.write("site/site.css", RULE + "\n@media (max-width: 600px) { [lang=en] .warning { display: block } }")
        self.assertEqual([(x["after"], x["severity"]) for x in self.run_json("watch", self.config)["result"]["direct"]], [("supported", "High")], "it was in a grave finding, which now is only about the other page")
        (told, state), = self.findings().items()
        self.assertEqual((state, "يمكن" in told), (("open", "High", 1), True), "the page that still has it describes the defect")
        self.write("site/site.css", "")
        self.cli("watch", self.config)
        self.assertEqual([x[0] for x in self.findings().values()], ["awaiting_verification"], "a repaired site never closes a finding by itself")
        self.write("site/site.css", RULE)
        self.cli("watch", self.config, code=1)
        self.assertEqual(list(self.findings().values()), [("open", "High", 2)])
        self.write("site/site.css", "")
        self.assertEqual([(x["after"], x["severity"]) for x in self.run_json("watch", self.config)["result"]["direct"]], [("supported", "High")] * 2, "the same for the first page and for the last one")

    def test_a_repaired_page_is_as_grave_as_its_gravest_difference_was(self):
        self.write("site/site.css", RULE)
        self.replace("site/en/delete/index.html", "Edit this page", "Edit page")
        self.cli("audit", self.config, code=1)
        self.write("site/site.css", RULE + "\n@media (max-width: 600px) { [lang=en] .warning { display: block } }")
        self.replace("site/en/delete/index.html", "Edit page", "Edit this page")
        self.assertEqual([(x["place"], x["after"], x["severity"]) for x in self.run_json("watch", self.config, code=None)["result"]["direct"]], [("en/delete.md", "supported", "High")])
        self.assertEqual(sorted(self.findings().values()), [("awaiting_verification", "Medium", 1), ("open", "High", 1)])

    def test_every_difference_of_a_page_has_its_own_finding(self):
        self.replace("site/en/delete/index.html", WARNING, "Administrators can delete records. This cannot be undone.")
        self.replace("site/en/delete/index.html", "<p>Open the list.</p>", "")
        self.replace("site/en/delete/index.html", "Edit this page", "Edit page")
        state = self.run_json("audit", self.config, code=1)["result"]["state"]
        self.assertEqual((state["pages"], state["owners"]), ({"contradicted": 1, "supported": 2}, {"publication": 3}))
        self.assertEqual(sorted(v for v in self.findings().values()), [("open", "High", 1), ("open", "Medium", 1), ("open", "Medium", 1)])
        self.replace("site/en/delete/index.html", "Edit page", "Edit this page")
        row, = self.run_json("watch", self.config, code=1)["result"]["direct"]
        self.assertEqual((row["before"], row["after"], len(row["changes"])), ("contradicted", "contradicted", 1))
        self.assertTrue(row["changes"][0].startswith("no longer: The site shows “Edit page”"), row["changes"])
        self.assertEqual(sorted(v[0] for v in self.findings().values()), ["awaiting_verification", "open", "open"])

    def test_text_of_an_older_revision_is_recognised(self):
        self.cli("audit", self.config)
        self.write("docs/i18n/en.json", json.dumps({"edit": "Improve this page", "home": "Home"}))
        self.replace("docs/en/delete.md", "Open the list.", "Open the archive.")
        rows = self.run_json("watch", self.config, code=1)["result"]["direct"]
        self.assertEqual([x["place"] for x in rows], ["en/delete.md", "en/index.md"])
        told = sorted(self.findings())
        self.assertEqual(len(told), 2)
        self.assertRegex(told[0], "The passage “Open the archive.” differs: “archive.” became “list.”. The site shows the text of revision content:")
        self.assertIn("still shows “Edit this page”. i18n/en.json says “Improve this page” now", told[1])
        # Captures in between do not change what is known about older texts.
        for word in ("binder", "drawer"):
            self.replace("docs/en/index.md", "Welcome", f"Welcome to the {word}")
            self.cli("snapshot", self.config)
            self.replace("docs/en/index.md", f"Welcome to the {word}", "Welcome")
            self.cli("snapshot", self.config)
        self.assertEqual(self.run_json("watch", self.config)["result"]["direct"], [])
        self.assertEqual(sorted(self.findings()), told)

    def test_another_title_concerns_every_page_that_links_to_it(self):
        for path in ("en/index.html", "en/delete/index.html"):
            self.replace(f"site/{path}", "</header>", '<a href="/en/delete/">Delete records</a></header>')
        self.cli("audit", self.config)
        self.replace("docs/en/delete.md", "# Delete records", "# Remove records")
        rows = self.run_json("watch", self.config, code=1)["result"]["direct"]
        self.assertEqual([x["place"] for x in rows], ["en/delete.md", "en/index.md"])
        self.assertIn("A link to en/delete.md still says “Delete records”. The page is called “Remove records” now", rows[1]["reason"])

    def test_life_of_a_shared_finding(self):
        """A person accepts it and sets its severity. A further page with the same defect opens it again."""
        except_for = "\n@media (max-width: 600px) {{ [lang={}] .warning {{ display: block }} }}"
        self.write("site/site.css", RULE + except_for.format("ar"))
        self.cli("audit", self.config, code=1)
        with Store.open(load_project(self.config).state, readonly=True) as store:
            found, = store.heads("finding")
        self.cli("review", "triage", self.config, found.id, "--status", "accepted", "--until", "2099-01-01T00:00:00Z", "--severity", "Low", "--reason", "Known.", "--actor", "reader-1")
        self.replace("site/en/delete/index.html", "<p>Open the list.</p>", "<p>Open the list.</p>\n\n")
        self.cli("watch", self.config, code=None)
        self.assertEqual(list(self.findings().values()), [("accepted", "Low", 1)], "nothing new happened")
        self.write("site/site.css", RULE)
        self.cli("watch", self.config, code=1)
        self.assertEqual(list(self.findings().values()), [("open", "Low", 2)], "the severity of a person stays")
        self.write("site/site.css", "")
        self.cli("watch", self.config)
        self.write("site/site.css", RULE + except_for.format("en"))
        self.cli("watch", self.config, code=1)
        (told, state), = self.findings().items()
        self.assertEqual((state, "يمكن" in told), (("open", "Low", 1), True), "only the page that has it now")
        for one, other, words in (("ar", "en", WARNING), ("en", "ar", "يمكن")):
            for before in ("", RULE):  # The other page follows on none and on both.
                for styles in (RULE + except_for.format(other), before, RULE + except_for.format(one)):
                    self.write("site/site.css", styles)
                    self.cli("watch", self.config, code=None)
                (told, state), = self.findings().items()
                self.assertEqual((state, words in told), (("open", "Low", 1), True), (one, before))

    def test_a_defect_that_moves_to_another_page_leaves_the_first(self):
        self.write("site/site.css", RULE)
        link = '<link rel="stylesheet" href="/site.css">'
        self.replace("site/ar/delete/index.html", link, "")
        self.cli("audit", self.config, code=1)
        self.replace("site/en/delete/index.html", link, "")
        self.cli("watch", self.config)
        self.assertEqual(list(self.findings().values()), [("awaiting_verification", "High", 1)])
        self.replace("site/ar/delete/index.html", "</title>", "</title>" + link)
        self.cli("watch", self.config, code=1)
        self.assertEqual(list(self.findings().values()), [("open", "High", 1)])

    def test_what_was_not_checked_is_no_finding(self):
        self.replace("site/en/delete/index.html", "/site.css", "/other.css")
        report = self.run_json("audit", self.config, code=None)
        self.assertEqual((report["completeness"], report["result"]["state"]["pages"], self.findings()), ("partial", {"insufficient": 1, "supported": 2}, {}))
        self.replace("site/en/delete/index.html", "Open the list.", "Close the list.")
        self.cli("watch", self.config, code=None)
        self.assertEqual(["“Open” became “Close”" in x for x in self.findings()], [True], "the open question about the style sheet is none")

    def test_a_capture_between_two_evaluations_can_explain_a_text(self):
        self.replace("site/en/delete/index.html", "Edit this page", "Improve")
        self.cli("audit", self.config)
        self.assertEqual(self.findings(), {}, "nobody knows where the text comes from")
        known = (self.base / "docs/i18n/en.json").read_text(encoding="utf-8")
        self.write("docs/i18n/en.json", json.dumps({"edit": "Improve", "home": "Home"}))
        self.cli("snapshot", self.config)
        self.write("docs/i18n/en.json", known)
        row, = self.run_json("watch", self.config, code=1)["result"]["direct"]
        self.assertIn("still shows “Improve”", row["reason"])
        self.assertIn("captures", row["path"][0]["reason"])
        self.assertEqual(self.run_json("watch", self.config, "--full")["result"]["direct"], [])

    def test_missing_added_and_renamed_pages(self):
        self.cli("audit", self.config)
        self.write("docs/en/export.md", "# Export\n\nChoose a format.\n")
        self.assertEqual([x["reason"].partition(". ")[0] for x in self.run_json("watch", self.config, code=1)["result"]["direct"]],
                         ["site/en/export/index.html: The site has no page for en/export.md"])
        (self.base / "docs/en/export.md").rename(self.base / "docs/en/save.md")
        self.build("en/export/index.html", "Export", "<h1>Export</h1><p>Choose a format.</p>")
        rows = self.run_json("watch", self.config, code=1)["result"]["direct"]
        self.assertEqual({x["place"]: x["after"] for x in rows}, {"en/save.md": "contradicted", "en/export/index.html": "contradicted"})
        self.assertIn("The site shows en/export/index.html, but en/export.md was removed", "".join(self.findings()))
        (self.base / "site/en/export/index.html").rename(self.base / "site/en/save.html")
        self.build("en/save/index.html", "Export", "<h1>Export</h1><p>Choose a format.</p>")
        (self.base / "site/en/save.html").unlink()
        self.cli("watch", self.config)
        self.assertEqual({v[0] for v in self.findings().values()}, {"awaiting_verification"})
        self.assertEqual(self.run_json("audit", self.config, code=1)["result"]["state"]["pages"], {"supported": 4})

    def test_deliberate_omission_needs_a_reason_and_stays_visible(self):
        self.replace("docs/en/delete.md", "Open the list.\n", "Open the list.\n\n## For the support team\n\nAsk for the number.\n")
        self.cli("audit", self.config, code=1)
        rule = '\n[[sites.omissions]]\nid = "support"\nreason = "Only the support team reads this."\npages = ["en/**"]\nheadings = ["For the support team"]\n'
        self.describe(SITE + rule)
        report = self.run_json("watch", self.config)
        self.assertEqual([(x["kind"], x["fields"]) for x in report["result"]["policy"]], [("site", ["omissions"])])
        self.assertEqual([x["after"] for x in report["result"]["direct"]], ["supported"])
        self.assertIn("left out on purpose: 1 passage, support. Only the support team reads this.", self.cli("site", self.config))
        self.replace("site/en/delete/index.html", f'<div class="warning"><p>{WARNING}</p></div>', "")
        self.cli("watch", self.config, code=1)  # The rule covers its section and nothing else.
        self.replace("site/en/delete/index.html", "<p>Open the list.</p>", f'<div class="warning"><p>{WARNING}</p></div><p>Open the list.</p><h2>For the support team</h2><p>Ask for the number.</p>')
        self.assertIn("support (covers_nothing)", self.cli("site", self.config))
        with self.assertRaisesRegex(InvalidInput, "expected pages, headings or texts"):
            self.describe(SITE + '\n[[sites.omissions]]\nid = "all"\nreason = "x"\n')
            load_project(self.config)

    def test_a_page_that_was_not_captured_is_no_proof(self):
        self.write("site/en/delete/index.html", b"\0\1\2" * 10)
        report = self.run_json("audit", self.config, code=3)
        self.assertEqual((report["result"]["state"]["pages"], self.findings()), ({"insufficient": 1, "supported": 2}, {}))
        self.assertEqual(self.run_json("site", self.config, code=3)["completeness"], "partial")

    def test_a_finding_stays_while_its_page_cannot_be_read(self):
        self.replace("site/en/delete/index.html", "Open the list.", "Close the list.")
        self.cli("audit", self.config, code=1)
        before = (self.base / "site/en/delete/index.html").read_bytes()
        self.write("site/en/delete/index.html", b"\0\1\2" * 10)
        self.cli("watch", self.config, code=1)
        self.assertEqual([x[0] for x in self.findings().values()], ["open"])
        self.write("site/en/delete/index.html", before.replace(b"Close the list.", b"Open the list."))
        self.cli("watch", self.config)
        self.assertEqual([x[0] for x in self.findings().values()], ["awaiting_verification"])

    def test_removing_the_site_from_the_project_withdraws_its_answers(self):
        self.write("site/site.css", RULE)
        self.cli("audit", self.config, code=1)
        self.describe("")
        report = self.run_json("watch", self.config, code=3)  # Nothing is left that could be examined.
        self.assertEqual((report["result"]["standing"]["pages"], [x[0] for x in self.findings().values()]), ({}, ["awaiting_verification"]))
        self.describe()
        self.cli("watch", self.config, code=1)
        self.assertEqual([x[0] for x in self.findings().values()], ["open"])

    def test_a_person_can_accept_a_page_until_it_changes(self):
        self.replace("site/en/delete/index.html", "Open the list.", "Open the list now.")
        self.cli("audit", self.config, code=1)
        with Store.open(load_project(self.config).state, readonly=True) as store:
            claim = next(d for d in store.heads("decision") if d.verdict == "contradicted").occurrence.partition("@")[0]
        self.cli("review", "decide", self.config, claim, "--verdict", "supported", "--reason", "The wording is fine", "--actor", "reader-1")
        self.assertEqual([x[0] for x in self.findings().values()], ["awaiting_verification"])
        self.assertEqual(self.run_json("watch", self.config)["result"]["direct"], [])
        self.replace("site/en/delete/index.html", "Open the list now.", "Open the list later.")
        self.cli("watch", self.config, code=1)
        self.assertEqual(sorted(x[0] for x in self.findings().values()), ["awaiting_verification", "open"])
        self.cli("review", "unlink", self.config, claim, "--reason", "x", "--actor", "reader-1", code=2)
        self.assertIn("[[sites.omissions]]", self.stderr)

    def test_other_parts_ignore_page_pairs(self):
        self.write("claims.toml", 'schema = 1\n[[claims]]\nid = "list"\ntext = "Open the list."\n\n[[claims.occurrences]]\nid = "list-en"\nsource = "docs"\npath = "en/delete.md"\n')
        self.cli("audit", self.config)
        self.cli("claims", self.config, self.base / "claims.toml")
        state = self.run_json("watch", self.config)["result"]["standing"]
        self.assertEqual((state["verdicts"], state["pages"], state["unlinked"], state["occurrences"]), ({}, {"supported": 3}, 1, {"resolved": 1}))
        self.cli("extract", self.config, "--source", "docs")
        rows = self.run_json("statements", self.config)["result"]["statements"]
        self.assertFalse([x for x in rows if x["text"].startswith("Readers get")])
        self.assertEqual(len([x for x in rows if x["text"] == "Open the list."]), 1)
        self.assertIn("Readers get docs/en/index.md as written at site/en/index.html", json.dumps(self.run_json("uses", self.config, "site/en/index.html")))

    def test_explain_names_the_differences(self):
        self.write("site/site.css", RULE)
        self.cli("audit", self.config, code=1)
        with Store.open(load_project(self.config).state, readonly=True) as store:
            finding = next(iter(store.heads("finding"))).id
        text = self.cli("explain", self.config, finding)
        self.assertIn("site.css:1 hides it", text)
        self.assertIn("publication: contradicted", text)


class SiteBaselineTests(SiteCase):
    def test_a_baseline_repeats_the_comparison_from_frozen_content(self):
        self.cli("audit", self.config)
        self.write("docs/i18n/en.json", json.dumps({"edit": "Improve this page", "home": "Home"}))
        self.write("site/site.css", RULE)
        self.cli("watch", self.config, code=1)
        frozen = self.run_json("baseline", "freeze", self.config)["result"]
        reasons = {b["reason"]: b["count"] for b in frozen["blockers"]}
        self.assertEqual(reasons["findings that are not closed"], 2)
        self.assertEqual(reasons["pages that nobody reviewed"], 3, "the written pages, and none of the site")
        self.assertTrue(self.run_json("baseline", "verify", self.config)["result"]["verified"])
        self.write("site/site.css", "")
        self.write("docs/en/index.md", "# Start\n")
        self.cli("watch", self.config, code=1)
        self.assertTrue(self.run_json("baseline", "verify", self.config)["result"]["verified"])
        self.cli("workspace", "backup", self.config, self.base / "copy")
        self.cli("workspace", "restore", self.config, self.base / "copy", "--state-dir", self.base / "other")
        self.assertTrue(self.run_json("baseline", "verify", self.config, "--state-dir", self.base / "other")["result"]["verified"])


class ConfigurationTests(SiteCase):
    def test_wrong_descriptions_are_refused(self):
        def refused(old: str, new: str, message: str) -> None:
            self.describe(SITE.replace(old, new))
            with self.subTest(new=new), self.assertRaisesRegex(InvalidInput, message):
                load_project(self.config)
        refused('source = "docs"', 'source = "other"', r"sites\[0\].source unknown source")
        refused('rendered = "site"', 'rendered = "docs"', "another source")
        refused('to = "{lang}/index.html"', 'to = "{name}/index.html"', "name")
        refused('to = "{lang}/index.html"', 'to = "{lang}/*.html"', "no wildcard")
        refused('own = ["404.html"]', 'own = ["../404.html"]', "own")
        refused('own = ["404.html"]', 'base = "help"', "base expected a path such as /docs/")
        refused('own = ["404.html"]', 'content = "main >"', "content")
        refused('own = ["404.html"]', 'includes = ["include"]', "expected {path}")
        refused('own = ["404.html"]', 'views = {page = "print/{target}"}', "reserved")
        refused('own = ["404.html"]', 'views = {print = "print/{other}"}', "print")
        refused('own = ["404.html"]', 'languages = {de = "de"}', "languages")
        refused('own = ["404.html"]', 'color = "red"', "color")
        self.describe(SITE.replace('own = ["404.html"]', 'views = {print = "print/{target}"}\nbase = "https://help.example.test/docs/"\ncontent = "main"'))
        self.assertEqual(load_project(self.config).sites[0].views, {"print": "print/{target}"})

    def test_a_written_page_without_an_address_is_told(self):
        self.write("docs/en/notes.txt", "Notes.\n")
        report = self.run_json("site", self.config, code=3)
        self.assertEqual([(x["subject"], x["reason"]) for x in report["diagnostics"]], [("site help", "no_address")])


class SiteWorld:
    """Edits a site at random and knows by itself which defects it has."""

    WORDS = "red green blue black white brown grey pink".split()

    def __init__(self, seed: int, roots: list[Path], write):
        self.random, self.roots, self.write_ = random.Random(seed), roots, write
        self.pages = {f"p{n}": {"text": self.word(), "warning": bool(n % 2), "shown": {}, "label": "Edit"} for n in range(5)}
        self.label, self.known, self.hiding, self.extra = "Edit", set(), False, set()
        self.saved = {r: {} for r in roots}
        for name in self.pages:
            self.build(name)
        self.save()

    def word(self) -> str:
        return self.random.choice(self.WORDS)

    def build(self, name: str) -> None:
        page_ = self.pages[name]
        page_["shown"] = {"text": page_["text"], "warning": page_["warning"], "label": self.label}

    def step(self) -> str:
        done = []
        for _ in range(self.random.randint(1, 3)):
            name = self.random.choice(sorted(self.pages))
            edit = self.random.choice(["edit", "build", "build", "label", "css", "drop", "drop_warning", "add", "remove", "stray", "sweep", "all", "hand"])
            page_ = self.pages[name]
            if edit == "edit":
                page_["text"] = self.word()
            elif edit == "build":
                self.build(name)
            elif edit == "label":
                self.label = self.word().title()
            elif edit == "css":
                self.hiding = not self.hiding
            elif edit == "drop":
                page_["shown"] = None
            elif edit == "hand" and page_["shown"]:
                page_["shown"]["label"] = self.word().title()
            elif edit == "drop_warning" and page_["shown"]:
                page_["shown"]["warning"] = False
            elif edit == "add":
                name = f"p{self.random.randint(5, 9)}"
                self.pages.setdefault(name, {"text": self.word(), "warning": self.random.random() < 0.5, "shown": None})
            elif edit == "remove" and len(self.pages) > 2:
                if (self.pages.pop(name)["shown"]) is not None:
                    self.extra.add(name)
            elif edit == "stray":
                self.extra.add(f"s{self.random.randint(0, 3)}")
            elif edit == "sweep":
                self.extra.clear()
            elif edit == "all":
                for other in self.pages:
                    self.build(other)
            done.append(f"{edit} {name}")
        self.extra -= {n for n, p in self.pages.items() if p["shown"] is not None}
        for name in self.extra & self.pages.keys():  # An old page stands where the new one belongs.
            self.extra.discard(name)
        self.save()
        return ", ".join(done)

    def save(self) -> None:
        self.known.add(self.label)  # A label that no capture ever saw could be anything, so nobody can call it old.
        files = {"docs/i18n/en.json": json.dumps({"edit": self.label}), "site/site.css": ".warning{display:none}" if self.hiding else ""}
        for name, page_ in self.pages.items():
            files[f"docs/en/{name}.md"] = f"# Page {name}\n\n" + (f":::warning\nNever open box {name}.\n:::\n\n" if page_["warning"] else "") + f"The {page_['text']} box opens first.\n"
            if (seen := page_["shown"]) is not None:
                body = f"<h1>Page {name}</h1>" + (f'<div class="warning"><p>Never open box {name}.</p></div>' if seen["warning"] else "") + f"<p>The {seen['text']} box opens first.</p>"
                files[f"site/en/{name}/index.html"] = page(body, title=f"Page {name}", head='<link rel="stylesheet" href="/site.css">').replace('<a href="/en/">Home</a>', "").replace("Built with care", seen["label"])
        for name in self.extra:
            files[f"site/en/{name}/index.html"] = page("<h1>Old</h1>", title="Old").replace('<a href="/en/">Home</a>', "").replace("Built with care", "")
        for root in self.roots:
            for path in self.saved[root].keys() - files.keys():
                (root / path).unlink()
            for path, text in files.items():
                if self.saved[root].get(path) != text:
                    (root / path).parent.mkdir(parents=True, exist_ok=True)
                    (root / path).write_text(text, encoding="utf-8", newline="\n")
            self.saved[root] = dict(files)

    def expected(self) -> tuple[dict[str, str], dict[tuple[str, ...], set[str]]]:
        """Verdict of every page, and the pages of every defect."""
        verdicts, defects = {}, {}
        for name, page_ in self.pages.items():
            seen, found = page_["shown"], []
            path = f"en/{name}.md"
            if seen is None:
                found.append(("page", path))
            else:
                if seen["text"] != page_["text"]:
                    found.append(("wording", path, page_["text"], seen["text"]))
                if page_["warning"] and not seen["warning"]:
                    found.append(("missing", path))
                if page_["warning"] and seen["warning"] and self.hiding:
                    found.append(("hidden",))
                if not page_["warning"] and seen["warning"]:
                    raise AssertionError("warnings are never removed from a written page")
                if seen["label"] != self.label and seen["label"] in self.known:
                    found.append(("string", seen["label"]))
            for defect in found:
                defects.setdefault(defect, set()).add(path)
            verdicts[path] = "contradicted" if found else "supported"
        for name in self.extra:
            verdicts[f"en/{name}/index.html"] = "contradicted"
            defects[("stray", name)] = {f"en/{name}/index.html"}
        return verdicts, defects


class SiteOracleTests(ProjectCase):
    """An incremental run and a full run must both find exactly the defects that the test put into the site."""

    World, more = SiteWorld, ()

    def site(self, root: Path) -> str:
        return source_toml("site", kind="html")

    def workspace(self, root: Path) -> Path:
        config = root / "project.toml"
        config.write_text('schema = 1\nproject = "sample-help"\nlanguages = ["en"]\nas_of = "2027-07-02T00:00:00Z"\n' + source_toml("docs") + self.site(root)
                          + '[[sites]]\nid = "help"\nsource = "docs"\nrendered = "site"\nstrings = ["i18n/{lang}.json"]\npages = [{from = "{lang}/{page}.md", to = "{lang}/{page}/index.html"}]\nown = ["index.html"]\n', encoding="utf-8")
        self.cli("init", config)
        self.cli("watch", config, *self.more, code=None)
        return config

    def observed(self, config: Path) -> tuple[dict[str, str], dict[tuple[str, ...], set[str]]]:
        with Store.open(load_project(config).state, readonly=True) as store:
            places = {o.id: o for o in store.heads("occurrence") if o.method == "site"}
            verdicts = {places[d.occurrence.partition("@")[0]].path: d.verdict for d in store.heads("decision") if places[d.occurrence.partition("@")[0]].state != "removed"}
            defects: dict[tuple[str, ...], set[str]] = {}
            for finding in store.heads("finding"):
                if finding.status == "open":
                    pages = {places[store.get(d).occurrence.partition("@")[0]].path for d in finding.decisions}
                    kind, cause = finding.extra["difference"], finding.extra["cause"]
                    name: tuple[str, ...] = (kind,)
                    if kind in ("page", "missing", "wording"):
                        name = (kind, min(pages))
                        if kind == "wording":
                            name = (*name, *finding.actual.partition("differs: ")[2].replace("“", "").replace("”", "").partition(".")[0].split(" became "))
                    elif kind == "string":
                        name = (kind, cause.removeprefix("string "))
                    elif kind == "stray":
                        name = (kind, min(pages).split("/")[1])
                    defects[name] = pages
        return verdicts, defects

    def replay(self, seed: int) -> None:
        quick, full = self.base / "quick", self.base / "full"
        world = self.World(seed, [quick, full], self.write)
        left, right = self.workspace(quick), self.workspace(full)
        self.assertEqual(self.observed(left), world.expected())
        for step in range(8):
            edits = world.step()
            with self.subTest(step=step, edits=edits):
                if world.random.random() < 0.2:  # A capture that no evaluation sees.
                    for config in (left, right):
                        self.cli("snapshot", config, *self.more, code=None)
                    edits += ", then " + world.step()
                if world.random.random() < 0.2:  # A label that was written for a moment only.
                    label, world.label = world.label, world.word().title()
                    world.save()
                    for config in (left, right):
                        self.cli("snapshot", config, *self.more, code=None)
                    edits += f", then {world.label} and back"
                    world.label = label
                    world.save()
                self.cli("watch", left, *self.more, code=None)
                other = self.run_json("watch", right, "--full", *self.more, code=None)
                self.assertEqual([x for x in other["result"]["direct"] if x["unexplained"]], [])
                self.assertEqual(self.observed(left), world.expected(), edits)
                self.assertEqual(reference.state(left), reference.state(right))
        self.assertEqual(self.run_json("watch", left, "--full", *self.more, code=None)["result"]["direct"], [], "a full recheck repeats nothing")

    def test_history_0(self):
        self.replay(0)

    def test_history_1(self):
        self.replay(1)

    def test_history_2(self):
        self.replay(2)

    def test_history_3(self):
        self.replay(3)

    def test_history_4(self):
        self.replay(4)

    def test_history_5(self):
        self.replay(5)


class LiveWorld(SiteWorld):
    """The same site on a server that sometimes does not answer, refuses or sends readers away."""

    ANSWERS = {"down": 500, "closed": 403, "away": 302}

    def __init__(self, seed: int, roots: list[Path], write):
        self.trouble: dict[str, str] = {}
        self.standing: dict[str, list[tuple[str, ...]]] = {}  # what was wrong when a page was last read
        super().__init__(seed, roots, write)

    def step(self) -> str:
        for _ in range(self.random.randint(0, 2)):
            name = self.random.choice([*sorted(self.pages), "s0", "s1", "site.css"])
            self.trouble.pop(name, None)
            if self.random.random() < 0.6:
                self.trouble[name] = self.random.choice(sorted(self.ANSWERS))
        return f"{super().step()} with {self.trouble}"

    def ask(self, target: str) -> Answer:
        found = self.saved[self.roots[0]]  # Both copies hold the same.
        if target == "/":
            names = sorted({p.split("/")[2] for p in found if p.startswith("site/en/")})
            return Answer(200, {"content-type": "text/html"}, page("<h1>All</h1>" + "".join(f'<a href="/en/{n}/">{n}</a>' for n in names)).encode("utf-8"))
        name = target.strip("/").removeprefix("en/")
        if status := self.ANSWERS.get(self.trouble.get(name, "")):
            return Answer(status, {"location": "https://other.example/"})
        path = "site" + target + ("index.html" if target.endswith("/") else "")
        return Answer(200, {"content-type": "text/css" if path.endswith("css") else "text/html"}, found[path].encode("utf-8")) if path in found else Answer(404)

    def expected(self) -> tuple[dict[str, str], dict[tuple[str, ...], set[str]]]:
        verdicts, defects = super().expected()
        now = {p: [d for d, pages in defects.items() if p in pages] for p in verdicts}
        if "site.css" in self.trouble:  # Nobody can tell what the site hides.
            for name, page_ in self.pages.items():
                path, hidden = f"en/{name}.md", ("hidden",)
                if page_["shown"] is not None:
                    other = [d for d in now[path] if d != hidden]
                    now[path] = other + [hidden] * (hidden in self.standing.get(path, []))
                    verdicts[path] = "contradicted" if other else "insufficient"
        for name in sorted(self.trouble.keys() - {"site.css"}):
            path = f"en/{name}.md" if name in self.pages else f"en/{name}/index.html"
            if path.endswith(".md") or path in self.standing:  # It may be gone by now, but nobody can tell.
                verdicts[path], now[path] = "insufficient", self.standing.get(path, [])
            else:  # Nobody wrote it and nobody ever saw it. The capture tells that it was not read.
                verdicts.pop(path, None)
                now.pop(path, None)
        self.standing = now
        return verdicts, {d: {p for p in now if d in now[p]} for d in dict.fromkeys(x for found in now.values() for x in found)}


class LiveOracleTests(SiteOracleTests):
    """What the server did not show is neither right nor wrong nor gone."""

    World = LiveWorld

    def setUp(self):
        super().setUp()
        outside = tempfile.TemporaryDirectory()
        self.addCleanup(outside.cleanup)
        allowed = Path(outside.name) / "allowed.toml"
        allowed.write_text('schema = 1\nproject = "sample-help"\n\n[[network]]\nsource = "site"\norigins = ["https://help.example"]\nuntil = "9998-12-31"\n', encoding="utf-8")
        self.more = "--permissions", allowed
        case = self

        class Client:
            def __init__(self, origin: str, private: bool, before=None):  # as the real one, which asks `before` each request whether to go on
                pass

            def ask(self, target: str, *, language: str = "", limit: int) -> Answer:
                return case.world.ask(target)

            def __enter__(self):
                return self

            def __exit__(self, *_: object) -> None:
                pass
        client = patch.object(fetch, "Client", Client)
        client.start()
        self.addCleanup(client.stop)

        def world(*args) -> LiveWorld:
            self.world = LiveWorld(*args)
            return self.world
        self.World = world

    def site(self, root: Path) -> str:
        return f'\n[[sources]]\nid = "site"\nkind = "live"\naddress = "https://help.example/"\nrole = "publication"\n'


if __name__ == "__main__":
    unittest.main()
