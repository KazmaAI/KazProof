"""Every format tells the same: the same records, the same numbers, whatever part of the audit it shows and for whom."""
from __future__ import annotations

from collections import Counter
from collections.abc import Iterable, Mapping
import csv
from dataclasses import dataclass, replace
from datetime import datetime, timezone
import html
import io
import json
from pathlib import Path
import re
import shutil
import sys
import tempfile
from typing import get_args
import unicodedata
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests")]

from kazproof import __version__
from kazproof.app.reporting import FORMATS, WRITERS
from kazproof.domain.records import Operator
from kazproof.evidence.assess import ENGINE
from kazproof.permissions import DETAILS, Sharing
from kazproof.report import machine, view
from kazproof.report.compose import anchor
from kazproof.report.select import select
from kazproof.report.share import share
from kazproof.report.texts import TEXTS, VALUES, Words
from support import invented, papers, typeface
from test_pages import Page
import test_report

ID = re.compile(r"(?<![\w-])finding:[0-9a-f]+(?![\w-])")
LANGUAGES = ("en", "ar")


@dataclass
class Told:
    """What a reader learns from one file. None if the format does not hold it."""

    findings: set[str] | None = None
    evidence: set[str] | None = None
    marks: set[str] | None = None  # the anchors of the evidence, where people read no IDs
    severities: dict[str, int] | None = None  # of outstanding findings
    total: int | None = None
    open: int | None = None
    causes: set[str] | None = None
    steps: int | None = None  # what a person has to decide


def _matrix(rows: list[list[str]], language: str) -> dict[str, int]:
    """Severities and the total from the table of a brief report, found by its words."""
    column = 0 if language == "en" else 1
    names = {x[column]: k for k, x in VALUES["severity"].items()}
    total = Words(language).text("total")
    head = next((r for r in rows if sum(c in names for c in r) and total in r), None)
    if head is None:
        return {}
    below = [r for r in rows[rows.index(head) + 1:] if r and any(x.isdecimal() for x in r)]
    last = below[0] if head[0] in names else next(r for r in below if r[0] == total)  # Without owners there is one row, and it has no name.
    return {names.get(name, "total"): int(cell) for name, cell in zip(head, last) if name in names or name == total and str(cell).isdecimal()}


def told(files: Mapping[str, bytes]) -> dict[str, Told]:
    """Reads every file with a reader that shares no code with its writer."""
    found: dict[str, Told] = {}

    def brief(name: str, rows: list[list[str]], language: str) -> None:
        numbers = _matrix(rows, language)
        said = re.sub(r"<[^>]+>|\]\([^)]*\)", " ", files[name].decode("utf-8")) if name in files else "\n".join(" ".join(r) for r in rows)
        steps = re.search(re.escape(Words(language).text("decisions")) + r"[^\d\n]*?\n?[^\d\n]*(\d+)", said)
        found[name] = Told(severities={k: n for k, n in numbers.items() if k != "total"}, total=numbers.get("total", 0), steps=int(steps[1]) if steps else 0)
    for name, data in files.items():
        language = name.split(".")[1] if name.count(".") > 1 else "en"
        if name.endswith(".html"):
            page = Page(data.decode("utf-8"))
            if name.startswith("brief"):
                cells = re.findall(r"<tr[^>]*>(.*?)</tr>", data.decode("utf-8"), re.S)
                brief(name, [[re.sub(r"<[^>]+>", "", c).strip() for c in re.findall(r"<t[hd][^>]*>(.*?)</t[hd]>", row, re.S)] for row in cells], language)
            else:
                found[name] = Told(set(ID.findall("\n".join(page.shown))), marks={x for x in page.ids if x.startswith("e-")})
        elif name.endswith(".md"):
            text = data.decode("utf-8")
            if name.startswith("brief"):
                brief(name, [[re.sub(r"\[([^\]]*)\]\([^)]*\)|\*\*|<[^>]+>", r"\1", c).strip() for c in row.strip("|").split("|")] for row in text.splitlines() if row.startswith("|")], language)
            else:
                found[name] = Told(set(ID.findall(text)), marks=set(re.findall(r'<a id="(e-[^"]+)">', text)))
        elif name.endswith(".pdf"):
            paper = papers.Paper(data)
            if name.startswith("brief"):
                found[name] = Told(total=_paper_total(paper, language))
            else:
                found[name] = Told(set(ID.findall(paper.text)), marks={x for x in paper.places if x.startswith("e-")})
        elif name.endswith(".xlsx"):
            sheets = papers.sheets(data)
            names = VALUES["sheet"]
            column = LANGUAGES.index(language)
            brief(f"{name} summary", [[str(c or "") for c in row] for row in sheets[names["summary"][column]]], language)
            rows = {t: sheets.get(names[t][column], [[]])[1:] for t in ("findings", "evidence", "open", "causes")}
            found[name] = Told({str(r[0]) for r in rows["findings"]}, {str(r[0]) for r in rows["evidence"]}, open=len(rows["open"]), causes={str(r[0]) for r in rows["causes"]})
        elif name == "report.json":
            wire = json.loads(data)
            done = ("closed", "withdrawn", "accepted")
            left = Counter(f["severity"] for f in wire["findings"] if f["status"] not in done)
            found[name] = Told({f["id"] for f in wire["findings"]}, {p["id"] for p in wire["proofs"]}, severities=dict(left), total=sum(left.values()), open=len(wire["open"]), causes={c["id"] for c in wire["causes"]},
                               steps=next((t["total"] for t in wire["totals"] if t["table"] == "decisions"), 0))
        elif name == "report.jsonl":
            lines = [json.loads(x) for x in data.decode("utf-8").splitlines()]
            found[name] = Told({x["id"] for x in lines if x["row"] == "finding"}, {x["id"] for x in lines if x["row"] == "proof"}, open=sum(x["row"] == "open" for x in lines), causes={x["id"] for x in lines if x["row"] == "cause"})
        elif name == "report.sarif":
            run = json.loads(data)["runs"][0]
            about = run["properties"]["notInThisFile"]
            found[name] = Told({x["properties"]["finding"] for x in run["results"]}, open=about.get("openQuestions", 0), total=sum("suppressions" not in x for x in run["results"]))
        elif name.endswith(".csv"):
            rows = list(csv.DictReader(io.StringIO(data.decode("utf-8-sig"), newline="")))
            if name == "findings.csv":
                found[name] = Told({x["finding"] for x in rows})
            elif name == "evidence.csv":
                found[name] = Told(evidence={x["evidence"] for x in rows})
            elif name == "open.csv":
                found[name] = Told(open=len(rows))
            elif name == "causes.csv":
                found[name] = Told(causes={x["cause"] for x in rows})
            elif name == "totals.csv":
                counts = {x["value"]: int(x["count"]) for x in rows if (x["table"], x["by"]) == ("outstanding", "severity")}
                found[name] = Told(severities={k: n for k, n in counts.items() if n}, total=sum(counts.values()), steps=sum(int(x["count"]) for x in rows if (x["table"], x["by"]) == ("decisions", "kind")))
    return found


def _paper_total(paper: papers.Paper, language: str) -> int:
    """The number at the end of the first row that holds nothing but figures and the word for all of them."""
    total = Words(language).text("total")
    word = total if language == "en" else total[::-1]
    for row in paper.leaves[0].rows():
        cells = [x for x in row.split() if x != word]
        if len(cells) > 1 and all(x.isdecimal() for x in cells):
            return int(cells[-1] if language == "en" else cells[0])
    return 0


class ParityCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(folder.cleanup)
        cls.given = typeface.save(Path(folder.name))

    def files(self, report: view.Report, formats: Iterable[str] = FORMATS) -> dict[str, bytes]:
        return {name: x if isinstance(x, bytes) else x.encode("utf-8") for form in formats for name, x in WRITERS[form](report, LANGUAGES, self.given).items()}

    def agree(self, report: view.Report, files: Mapping[str, bytes]) -> None:
        """Each file against the view, record by record and number by number."""
        findings, evidence, marks = {f.id for f in report.findings}, {p.id for p in report.proofs}, {anchor("e", p.id) for p in report.proofs}
        severities = {k: n for k, n in report.total("outstanding", "severity").counts.items() if n}
        causes, steps = {c.id for c in report.causes}, report.count("decisions")
        seen = told(files)
        self.assertEqual(len(seen), 24)
        for name, one in seen.items():
            with self.subTest(file=name):
                shown = {f.id for f in report.findings if f.status not in ("closed", "withdrawn")} if name.endswith(".sarif") else findings
                self.assertEqual(one.findings if one.findings is not None else shown, shown)
                self.assertEqual(one.evidence if one.evidence is not None else evidence, evidence)
                self.assertEqual(one.marks if one.marks is not None else marks, marks)
                self.assertEqual({k: n for k, n in (one.severities or severities).items() if n}, severities)
                self.assertEqual(one.total if one.total is not None else report.count("outstanding"), report.count("outstanding"))
                self.assertEqual(one.open if one.open is not None else report.count("open"), report.count("open"))
                self.assertEqual(one.causes if one.causes is not None else causes, causes)
                self.assertEqual(one.steps if one.steps is not None else steps, steps)


class InventedTests(ParityCase):
    report = invented.report(72, sources=4)

    def test_the_whole_report(self):
        for report in (self.report, invented.report(60, shared=60, places=1), invented.report(0), invented.report(5, compared=False, complete=True)):
            files = self.files(report)
            self.agree(report, files)
        self.assertEqual(len(files), 24)

    def test_parts_of_it(self):
        for wanted in ({"severity": ["High", "Low"]}, {"source": ["source-1"], "status": ["closed", "accepted"]}, {"question": ["translation"], "owner": ["docs", "policy"]}):
            part = select(self.report, wanted)
            self.assertLess(len(part.findings), len(self.report.findings))
            self.agree(part, self.files(part))

    def test_for_others(self):
        names = [s.name for s in self.report.sources]
        for sources, show in ((names, DETAILS), (names[1:3], ("conclusions", "ids")), (names[:2], [d for d in DETAILS if d != "ids"])):
            shared = share(self.report, Sharing("public", "Help", tuple(sources), datetime(2100, 1, 1, tzinfo=timezone.utc), tuple(show)))
            self.assertGreater(len(shared.findings), 10)
            self.agree(shared, self.files(shared))

    def test_the_readers_notice_a_difference(self):
        """Every file of a report with one finding less tells something else."""
        report = invented.report(24)
        gone = next(f for f in report.findings if f.outstanding and f.cause is None and len(f.places) == 1)
        proofs = {e for a in report.answers if a.id in gone.answers for e in a.evidence}
        less = view.verify(view.counted(replace(report, findings=tuple(f for f in report.findings if f is not gone), answers=tuple(a for a in report.answers if a.id not in gone.answers), proofs=tuple(p for p in report.proofs if p.id not in proofs), open=report.open[1:])))
        first, second = told(self.files(report)), told(self.files(less))
        self.assertEqual([name for name in first if first[name] == second[name]], ["causes.csv"], "this finding has no cause")


class RealCase(test_report.Cases):
    """The example release after the product changed."""

    def setUp(self):
        super().setUp()
        self.changed()
        self.given = [x for path in typeface.save(self.base) for x in ("--font", path)]

    def every(self, config: Path, folder: Path, *args: object) -> dict[str, bytes]:
        self.cli("report", config, *(x for form in FORMATS for x in ("--format", form)), "--in", "en", "--in", "ar", *self.given, "--output", folder, *args)
        return {p.name: p.read_bytes() for p in folder.iterdir()}


class RestoredTests(RealCase):
    def test_a_restored_copy_writes_every_file_again(self):
        """Neither the sources nor the network are needed, and nothing that was on the first computer."""
        self.cli("baseline", "freeze", self.config, "--reason", "After the change")
        kept, = {x["id"] for x in self.result("baseline", "list", self.config)["baselines"]} - {self.frozen}
        asked = ((), ("--baseline", kept), ("--baseline", self.frozen, "--compared-with", "none"), ("--severity", "High", "--language", "ar"))
        first = [self.every(self.config, self.base / f"first-{n}", *args) for n, args in enumerate(asked)]
        self.assertEqual([len(x) for x in first], [25] * 4)
        self.assertEqual(len({x["report.json"] for x in first}), 4)
        self.cli("workspace", "backup", self.config, self.base / "saved")
        other = self.base / "elsewhere"
        other.mkdir()
        shutil.copy(self.config, other / "project.toml")
        shutil.rmtree(self.root)
        self.cli("workspace", "restore", other / "project.toml", self.base / "saved")
        for n, args in enumerate(asked):
            again = self.every(other / "project.toml", self.base / f"second-{n}", *args)
            self.assertEqual({name for name in first[n] if again.get(name) != first[n][name]}, set(), args)


class ReviewTests(RealCase):
    """A report for others is read word by word. Each word must come from the listed pages, from the permission or from the words that every report has."""

    WORD = re.compile(r"[^\W\d_]{2,}")

    def words(self, *texts: str) -> set[str]:
        """Without vowel signs, which a PDF draws on their own, and without joined forms of letters."""
        return {w.casefold() for text in texts for w in self.WORD.findall("".join(x for x in unicodedata.normalize("NFKD", text) if not unicodedata.combining(x)))}

    def strings(self, value: object) -> Iterable[str]:
        """The values of a JSON file. Names of fields are part of the format."""
        if isinstance(value, dict):
            for item in value.values():
                yield from self.strings(item)
        elif isinstance(value, list):
            for item in value:
                yield from self.strings(item)
        elif isinstance(value, str) and not re.fullmatch("[0-9a-f]{64}", value):  # Digests of the files themselves.
            yield value

    def shown(self, name: str, data: bytes) -> str:
        if name.endswith(".html"):
            return "\n".join(Page(data.decode("utf-8")).shown)
        if name.endswith((".json", ".sarif")):
            return "\n".join(self.strings(json.loads(data)))
        if name.endswith(".jsonl"):
            return "\n".join(x for line in data.decode("utf-8").splitlines() for x in self.strings(json.loads(line)))
        if name.endswith(".xlsx"):
            return "\n".join(str(x) for title, rows in papers.sheets(data).items() for row in ([title], *rows) for x in row if x)
        if name.endswith(".pdf"):
            paper = papers.Paper(data)
            return "\n".join([paper.title, *paper.outline(), *(s.read for leaf in paper.leaves for s in leaf.shows), *(b for leaf in paper.leaves for _, _, b in leaf.links)])
        return re.sub(r"</?[a-z]+[^>]*>|\]\([^)]*\)", " ", data.decode("utf-8-sig"))

    def usual(self) -> set[str]:
        """What every report can say, whatever was audited: its catalog, the values of the format, and names of files."""
        catalog = [x for pair in TEXTS.values() for x in pair] + [x for group in VALUES.values() for pair in group.values() for x in pair] + [k for group in VALUES.values() for k in group]
        columns = [c for table in machine.tables(invented.report(3)) for c in (table.name, *table.columns)]
        fixed = ["kazproof report brief files manifest json jsonl sarif csv xlsx html pdf md schemastore org https finding occurrence claim decision evidence baseline snapshot record row end true false none external", "English العربية", "ltr rtl en ar fr",
                 *view.TABLES, *DETAILS, "The audit is incomplete. More may be wrong than these results show.", "The root folder or address of the source .", "Mon UTC GMT", *get_args(view.Standing), *get_args(view.OpenKind), *get_args(Operator), "day days occ", ENGINE, __version__, "unicodeCodePoints"]
        return self.words(*catalog, *columns, *fixed)

    def unexplained(self, files: Mapping[str, bytes], *allowed: str) -> dict[str, set[str]]:
        known = self.usual() | self.words(*allowed)
        around = " ".join(known)  # A PDF divides long words.
        return {name: wrong for name, data in files.items() if (wrong := {w for w in self.words(self.shown(name, data)) if w not in known and not (name.endswith(".pdf") and w in around)})}

    def test_every_word_of_a_public_file_is_accounted_for(self):
        permission = self.base / "sharing.toml"
        permission.write_text('schema = 1\nproject = "one-release"\n[[sharing]]\naudience = "customers"\ntitle = "Help of the record service"\nsources = ["guide", "site"]\nuntil = "2099-12-31"\nshow = ["conclusions", "owners"]\n', encoding="utf-8")
        public = self.every(self.config, self.base / "public", "--for", "customers", "--permissions", permission)
        pages = [x for name in ("guide", "site") for path in (self.root / name).rglob("*") if path.is_file() for x in (path.relative_to(self.root).as_posix(), html.unescape(path.read_text(encoding="utf-8")))]
        self.assertEqual(self.unexplained(public, "customers", "Help of the record service", *pages), {})
        # The same review of the complete report finds what must not leave the house.
        complete = self.every(self.config, self.base / "own")
        own = self.unexplained(complete, "customers", "Help of the record service", *pages)
        for name in ("report.en.html", "report.ar.html", "report.en.md", "report.ar.pdf", "report.sarif", "report.json", "report.jsonl", "report.en.xlsx"):
            self.assertLessEqual({"toml", "plans"}, own[name], f"{name}: files of the product")
        # "Settings" is also a page of the window, which every report can name, so the file is looked for by its whole name.
        named = lambda files: {name for name, data in files.items() if "settings.toml" in re.sub(r"\s", "", self.shown(name, data)).casefold()}  # noqa: E731
        self.assertEqual((named(public), {"report.en.html", "report.ar.html", "report.en.md", "report.ar.pdf", "report.sarif", "report.json", "report.jsonl", "report.en.xlsx"} - named(complete)), (set(), set()))
        self.assertIn("sam", own["report.en.html"], "who read the pages")
        # What the product does now is a value of a source that is not listed.
        now = lambda files: {name for name, data in files.items() if re.search(r"(?<![\w.:-])14 (?:days|jours|يوم)", self.shown(name, data))}  # noqa: E731
        self.assertEqual((now(public), {"report.en.html", "report.ar.html", "report.en.md", "report.en.pdf"} - now(complete)), (set(), set()))


if __name__ == "__main__":
    unittest.main()
