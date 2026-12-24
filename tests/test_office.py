"""Word, Excel and PowerPoint files from the capture to the report. The readers have tests of their own."""
from __future__ import annotations

from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests")]

from kazproof.extract.documents import OFFICE, TRANSCRIBERS, transcriber
from kazproof.project import load_project
from kazproof.sources.manifest import media_type
from kazproof.storage.store import Store
from support import office
from support.project import ProjectCase, source_toml

CLAIMS = '''schema = 1
[[selectors]]
id = "days"
source = "product"
path = "limits.json"
key = "keep_days"
[[selectors]]
id = "team"
source = "product"
path = "plans.xlsx"
form = "cell"
key = "Team | People"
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
path = "guide.docx"
[[claims.occurrences]]
id = "guide-ar"
source = "help"
path = "guide-ar.docx"
quote = "تُحفظ السجلات لمدة 30 يومًا."
[[claims]]
id = "slides"
text = "Records are kept for 14 days."
subject = "retention"
operator = "eq"
value = 14
unit = "day"
evidence = ["days"]
[[claims.occurrences]]
id = "slide"
source = "help"
path = "intro.pptx"
page = 2
[[claims]]
id = "people"
text = "A team shares its lists with 50 people."
subject = "sharing"
operator = "eq"
value = 50
unit = "person"
evidence = ["team"]
[[claims.occurrences]]
id = "team"
source = "help"
path = "guide.docx"
'''
RULE = '\n[[rules]]\nid = "limits"\nquestion = "behavior"\nwithin = "help"\nauthority = ["product"]\ntargets = ["help"]\nrequire_approval = false\n'
OLD = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + bytes(600)


def guide(*first: str, days: int = 30) -> bytes:
    return office.docx("".join(first) + office.par("Retention", style="Heading1") + office.par("Records are kept for ", f"{days}", " days.") + office.par("A team shares its lists with 50 people."), styles=office.HEADINGS)


def slides(days: int = 14) -> bytes:
    return office.pptx(office.item("Welcome", kind="title"), office.item("Retention", kind="title") + office.item(f"Records are kept for {days} days.", idx=1))


def plans(people: int = 50) -> bytes:
    return office.xlsx(office.lines(["Plan", "Records", "People"], ["Basic", 30, 8], ["Team", 90, people]), names=["Plans"])


class OfficeCase(ProjectCase):
    def setUp(self):
        super().setUp()
        self.write("help/guide.docx", guide())
        self.write("help/guide-ar.docx", office.docx(office.par("تُحفظ السجلات لمدة 30 يومًا.", props="<w:bidi/>")))
        self.write("help/intro.pptx", slides())
        self.write("product/plans.xlsx", plans())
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


class JourneyTests(OfficeCase):
    def test_statements_are_checked_and_places_can_be_found_in_the_program(self):
        self.assertEqual(self.judged(), {
            "guide": ("supported", "guide.docx word/document.xml /body/p[2]"), "guide-ar": ("supported", "guide-ar.docx word/document.xml /body/p[1]"),
            "slide": ("contradicted", "intro.pptx page 2 ppt/slides/slide2.xml /cSld/spTree/sp[2]/txBody/p[1]"), "team": ("supported", "guide.docx word/document.xml /body/p[3]")})
        for path, place, text in (("help/guide.docx", "word/document.xml /body/p[2]", "Records are kept for 30 days."), ("help/intro.pptx", "ppt/slides/slide2.xml /cSld/spTree/sp[2]/txBody/p[1]", "Records are kept for 14 days.")):
            self.assertEqual(office.plain(office.named((self.base / path).read_bytes(), place)), office.plain(text))

    def test_only_the_changed_words_are_judged_again(self):
        self.judged()
        self.write("help/guide.docx", guide(office.par("News come first.")))  # Every place below moves.
        self.write("help/intro.pptx", slides(30))
        self.write("claims.toml", CLAIMS.replace("14", "30"))
        found = self.judged()
        self.assertEqual((found["guide"], found["slide"][0]), (("supported", "guide.docx word/document.xml /body/p[3]"), "supported"))
        self.write("product/plans.xlsx", plans(40))
        self.assertEqual(self.judged()["team"][0], "contradicted")

    def test_every_report_names_the_place(self):
        self.judged()
        self.cli("report", self.config, "--output", self.base / "out", *(x for f in ("html", "markdown", "json", "csv", "sarif") for x in ("--format", f)), code=None)
        for name in ("report.en.md", "report.en.html", "report.json", "findings.csv", "report.sarif"):
            [file] = (self.base / "out").rglob(name)
            text = file.read_text(encoding="utf-8").replace("<wbr>", "")
            self.assertIn("intro.pptx", text, name)
            self.assertRegex(text, r"/cSld/spTree/sp\[2\]/txBody/p\[1\]", name)

    def test_evidence_in_a_workbook_is_quoted_with_its_words(self):
        """For a person, and for a model that is asked. Both see what is written in the cell and nothing of the packed file."""
        self.write("product/plans.xlsx", plans(40))
        self.judged()
        found = [x for item in self.result("next", self.config, code=None)["items"] for x in item["evidence"]]
        self.assertEqual({(x["at"], x["text"]) for x in found}, {("plans.xlsx Plans!C3", "40"), ("limits.json:1", '"keep_days": 30')})

    def test_documents_are_compared_with_each_other(self):
        self.cli("snapshot", self.config)
        self.cli("extract", self.config)
        found = self.cli("compare", self.config, code=None)
        self.assertIn("value: 14 days, first: 30 days", found)
        self.assertIn("intro.pptx page 2", found)

    def test_files_that_cannot_be_read_say_what_to_do(self):
        for name, body, reason in (("old.doc", OLD, "save it in the current one"), ("old.xls", OLD, "save it in the current one"), ("locked.docx", OLD + "EncryptedPackage".encode("utf-16-le"), "protected by a password"),
                                   ("broken.pptx", b"PK\x03\x04nothing", "damaged or not a file of Office"), ("other.docx", plans(), "it is a file of Excel and not of Word")):
            self.write(f"help/{name}", body)
            with self.subTest(name):
                self.cli("snapshot", self.config)
                self.assertIn(reason, self.cli("extract", self.config, code=3))
                self.assertIn(reason, self.cli("read", self.config, "help", name, code=3))
        self.assertEqual(self.judged()["guide"][0], "supported")  # The others are read as before.


class TypeTests(unittest.TestCase):
    def test_every_ending_has_its_reader(self):
        for name, endings in (("word", "docx dotx docm dotm doc"), ("excel", "xlsx xltx xlsm xltm xlsb xls"), ("powerpoint", "pptx potx ppsx pptm potm ppsm ppt")):
            for ending in endings.split():
                with self.subTest(ending):
                    self.assertEqual(transcriber(media_type(f"a.{ending.upper()}")).name, name)
        self.assertEqual({by.name for by in OFFICE}, {"word", "excel", "powerpoint"})
        self.assertEqual(sum(map(len, OFFICE.values())), len([k for k, v in TRANSCRIBERS.items() if v in OFFICE]))
        self.assertIsNone(transcriber(media_type("a.odt")))


if __name__ == "__main__":
    unittest.main()
