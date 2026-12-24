"""PDF files from the capture to the report: places that a person finds again, scanned pages, and files that come from a website."""
from __future__ import annotations

import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests")]

from kazproof.extract.pdf import read_pdf
from kazproof.project import load_project
from kazproof.storage.store import Store
from support.paper import WIDE, Paper, line, simple
from support.project import ProjectCase, source_toml
from test_live import LiveProjectCase, page

CLAIMS = '''schema = 1
[[selectors]]
id = "days"
source = "product"
path = "limits.json"
key = "keep_days"
[[claims]]
id = "retention"
text = "Records are kept for 30 days."
subject = "retention"
operator = "eq"
value = 30
unit = "day"
evidence = ["days"]
[[claims.occurrences]]
id = "guide"
source = "help"
path = "guide.pdf"
page = 2
[[claims.occurrences]]
id = "guide-ar"
source = "help"
path = "guide-ar.pdf"
quote = "تُحفظ السجلات لمدة 30 يومًا."
[[claims]]
id = "leaflet"
text = "Records are kept for 14 days."
subject = "retention"
operator = "eq"
value = 14
unit = "day"
evidence = ["days"]
[[claims.occurrences]]
id = "leaflet"
source = "help"
path = "leaflet.pdf"
'''
RULE = '\n[[rules]]\nid = "limits"\nquestion = "behavior"\nwithin = "help"\nauthority = ["product"]\ntargets = ["help"]\nrequire_approval = false\n'


def guide(days: int = 30, *first: str) -> bytes:
    lines = [*first, f"Records are kept for {days} days."]
    return simple(line("Welcome", 20, 170, 20), line("Retention", 20, 170, 20) + "".join(line(text, 20, 120 - 40 * n) for n, text in enumerate(lines)))


def arabic(days: int = 30) -> bytes:
    paper = Paper()
    paper.page(paper.say(f"تُحفظ السجلات لمدة {days} يومًا.", WIDE - 20, 150, right=True))
    return paper.file()


class PdfCase(ProjectCase):
    def setUp(self):
        super().setUp()
        self.write("help/guide.pdf", guide())
        self.write("help/guide-ar.pdf", arabic())
        self.write("help/leaflet.pdf", guide(14))
        self.write("product/limits.json", '{"keep_days": 30}')
        self.write("claims.toml", CLAIMS)
        self.configure(source_toml("help", extra='owner = "Docs"'), source_toml("product", role="behavior"), rules=RULE)
        self.cli("init", self.config)

    def judged(self) -> dict[str, tuple[str, str]]:
        """What was decided for each place, and where that place is."""
        self.cli("snapshot", self.config)
        self.cli("claims", self.config, self.base / "claims.toml")
        self.cli("audit", self.config, code=None)
        with Store.open(load_project(self.config).state, readonly=True) as store:
            verdicts = {d.occurrence.partition("@")[0]: d.verdict for d in store.heads("decision")}
            return {o.id.partition(":")[2]: (verdicts.get(o.id, ""), o.locator.label()) for o in store.heads("occurrence")}


class JourneyTests(PdfCase):
    def test_statements_are_checked_at_their_page_and_box(self):
        found = self.judged()
        self.assertEqual({k: v for k, (v, _) in found.items()}, {"guide": "supported", "guide-ar": "supported", "leaflet": "contradicted"})
        self.assertEqual(found["leaflet"][1], "leaflet.pdf page 2 box 20 70 152 84")
        self.assertRegex(found["guide-ar"][1], r"^guide-ar\.pdf page 1 box \d+ 40 280 54$")

    def test_only_the_changed_words_are_judged_again(self):
        self.judged()
        self.write("help/guide.pdf", guide(30, "News come first."))  # The statement moves down.
        self.write("help/leaflet.pdf", guide(30))
        self.write("claims.toml", CLAIMS.replace("14", "30"))
        self.assertEqual({k: v for k, v in self.judged().items() if k != "guide-ar"}, {"guide": ("supported", "guide.pdf page 2 box 20 110 152 124"), "leaflet": ("supported", "leaflet.pdf page 2 box 20 70 152 84")})
        self.write("help/guide-ar.pdf", arabic(60))
        self.judged()
        self.assertIn("the statement is no longer in guide-ar.pdf", self.cli("next", self.config, code=None))

    def test_every_report_names_the_place(self):
        self.judged()
        self.cli("report", self.config, "--output", self.base / "out", *(x for f in ("html", "markdown", "json", "csv", "sarif") for x in ("--format", f)), code=None)
        for name in ("report.en.md", "report.en.html", "report.json", "findings.csv", "report.sarif"):
            [file] = (self.base / "out").rglob(name)
            text = file.read_text(encoding="utf-8").replace("<wbr>", "")
            self.assertIn("leaflet.pdf", text, name)
            if name == "report.json":
                [spot] = [x["spot"] for x in json.loads(text)["places"] if x["id"] == "occ:leaflet"]
                self.assertEqual((spot["page"], spot["pointer"], spot["start_line"]), (2, "box 20 70 152 84", None))
            else:
                self.assertIn("box 20 70 152 84", text, name)
                self.assertIn("page 2", text, name)

    def test_documents_are_compared_with_each_other(self):
        self.cli("snapshot", self.config)
        self.cli("extract", self.config)
        found = self.cli("compare", self.config, code=None)
        self.assertIn("value: 14 days, first: 30 days", found)
        self.assertIn("leaflet.pdf page 2 box 20 70 152 84", found)
        self.cli("audit", self.config, code=None)
        shown = self.cli("next", self.config, "--kind", "comparison", code=None).split("\n\n")[1]
        self.assertRegex(shown, r"""^comparison:\w+  comparison  help/leaflet\.pdf page 2 box 20 70 152 84
  Records are kept for 14 days\.
    disagreement  help/guide\.pdf page 2 box 20 70 152 84  Records are kept for 30 days\.
    value: 14 days, first: 30 days
  Somebody corrects a document, or a person says why nothing has to change\.""")

    def test_evidence_in_a_page_is_quoted_with_its_words(self):
        self.write("product/limits.pdf", guide(30))
        self.write("claims.toml", CLAIMS.replace('path = "limits.json"\nkey = "keep_days"', 'path = "limits.pdf"\nquote = "Records are kept for 30 days."'))
        self.judged()
        found = [x for item in self.result("next", self.config, code=None)["items"] for x in item["evidence"]]
        self.assertEqual({(x["at"], x["text"]) for x in found}, {("limits.pdf page 2 box 20 70 152 84", "Records are kept for 30 days.")})

    def test_files_that_cannot_be_read_say_why(self):
        paper = Paper()
        paper.page(line("Records are kept for 30 days.", 20, 150))
        for name, body, reason in (("locked.pdf", paper.file("/Encrypt<</Filter/Standard/V 1/R 2>>"), "it is encrypted, so only a program with its password can read it"), ("broken.pdf", b"%PDF-1.7\nnothing", ""), ("other.pdf", b"PK\x03\x04", "")):
            self.write(f"help/{name}", body)
            with self.subTest(name):
                self.cli("snapshot", self.config)
                for found in (self.cli("extract", self.config, code=3), self.cli("read", self.config, "help", name, code=3)):
                    self.assertIn(name, found)
                    self.assertIn(reason, found)
        self.assertEqual(self.judged()["guide"][0], "supported")  # The others are read as before.


class PublishedTests(LiveProjectCase):
    def test_a_file_of_a_website_is_read_and_compared(self):
        self.web.pages["/en/keep/"] = page("Keep", '<p>Records are kept for 30 days.</p><a href="/en/guide.pdf">Guide</a>')
        self.web.pages["/en/guide.pdf"] = (200, {"content-type": "application/pdf"}, guide(14))
        self.cli("snapshot", self.config, "--permissions", self.allowed)
        self.cli("extract", self.config, "--source", "site", code=None)
        found = {(x["path"], x["at"]) for x in self.result("statements", self.config, code=None)["statements"] if "14 days" in x["text"]}
        self.assertEqual(found, {("en/guide.pdf", "page 2 box 20 70 152 84")})


class PlainTests(unittest.TestCase):
    def test_the_invented_files_say_what_the_tests_expect(self):
        self.assertIn("Records are kept for 14 days.", read_pdf(guide(14)).text)
        self.assertEqual(read_pdf(arabic()).text, "تُحفظ السجلات لمدة 30 يومًا.")


if __name__ == "__main__":
    unittest.main()
