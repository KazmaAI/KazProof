"""Reports for spreadsheets and for editors: XLSX and SARIF."""
from __future__ import annotations

from collections import Counter
from dataclasses import replace
from datetime import datetime, timezone
import io
import json
from pathlib import Path
import re
import sys
import unittest
from urllib.parse import unquote
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests")]

from kazproof.domain.errors import InvalidInput
from kazproof.permissions import Sharing
from kazproof.report import machine, sarif, view, xlsx
from kazproof.report.document import visible
from kazproof.report.select import select
from kazproof.report.share import share
from kazproof.report.texts import VALUES, Words
from support import invented, papers, sarif as format_
import test_report


SELDOM = {"number", "audit", "earlier_statement", "became", "today"}  # What only an earlier audit fills. The sheets leave out those that are empty in every row, and no other column.


def cells(report: view.Report, language: str = "en") -> dict[str, list[list[str | int | None]]]:
    return papers.sheets(xlsx.write(report, language))


class SheetTests(unittest.TestCase):
    report = invented.report(72)

    def test_the_same_rows_as_in_the_tables(self):
        for language in ("en", "ar"):
            words, found = Words(language), cells(self.report, language)
            for table in machine.tables(self.report):
                name = words.name("sheet", table.name)
                if name is None:
                    self.assertEqual(table.name, "totals")
                    continue
                rows = found[name]
                there = [n for n, c in enumerate(table.columns) if c not in SELDOM or any(row[n] not in (None, "") for row in table.rows)]
                self.assertEqual(rows[0], [words.name("column", table.columns[n]) for n in there])
                self.assertEqual(len(rows) - 1, len(table.rows))
                for row, wanted in zip(rows[1:], table.rows):
                    row = [*row, *[None] * (len(there) - len(row))]
                    for column, shown, value in zip([table.columns[n] for n in there], row, [wanted[n] for n in there]):
                        if column in ("finding", "title", "statement", "path", "text", "excerpt", "id", "place", "observed", "stated", "detail", "scope", "line", "actor", "source", "revision", "snapshot", "files"):
                            self.assertEqual(shown, None if value in (None, "") else visible(value) if isinstance(value, str) else value, column)
                        else:
                            self.assertEqual(shown is None, value in (None, ""), column)

    def test_the_columns_of_an_earlier_audit(self):
        """They are there as soon as one row fills them, with the words of the page of today and the state in the language of the report."""
        now = view.Today("changed", "The page says this now.", True, 4)
        at = next(n for n, f in enumerate(self.report.findings) if f.places)
        old = self.report.findings[at]
        findings = [*self.report.findings]
        findings[at] = replace(old, origin="F-7", audit="october", earlier=(view.Earlier(old.places[0], "The page said this.", now),))
        report = replace(self.report, findings=tuple(findings), places=tuple(replace(p, today=now) if p.id == old.places[0] else p for p in self.report.places))
        for language in ("en", "ar"):
            words, found = Words(language), cells(report, language)
            for sheet, wanted in (("findings", {"number": "F-7", "audit": "october", "earlier_statement": "The page said this.", "became": VALUES["became"]["changed"][language == "ar"], "today": now.text}),
                                  ("statements", {"became": VALUES["became"]["changed"][language == "ar"], "today": now.text})):
                head, *rows = found[words.name("sheet", sheet)]
                places = [head.index(words.name("column", c)) for c in wanted]
                self.assertIn([*wanted.values()], [[row[n] for n in places] for row in rows if len(row) > max(places)], (language, sheet))
                none = cells(self.report, language)[words.name("sheet", sheet)][0]
                self.assertFalse({words.name("column", c) for c in wanted if c != "number"} & set(none))

    def test_every_column_and_value_has_a_name_in_both_languages(self):
        groups = {"severity": "severity", "owner": "owner", "status": "status", "since": "since", "verdict": "verdict", "standing": "standing", "state": "state", "role": "role", "approval": "approval", "completeness": "completeness"}
        for language in (0, 1):
            code = ("en", "ar")[language]
            found = cells(self.report, code)
            for table in machine.tables(self.report):
                if table.name == "totals":
                    continue
                self.assertLessEqual(set(table.columns), set(VALUES["column"]), table.name)
                rows = found[VALUES["sheet"][table.name][language]]
                about = {**groups, "status": "cause", "since": "changed cause", "correction": "correction"} if table.name == "causes" else groups
                for at, column in enumerate(table.columns):
                    if column in about and table.name != "evidence":
                        shown = {r[at] for r in rows[1:] if at < len(r)} - {None}
                        self.assertLessEqual(shown, {x[language] for x in VALUES[about[column]].values()}, (table.name, column))
        self.assertEqual(found["الأدلة"][1][5], "وُجد")

    def test_nothing_runs(self):
        for language in ("en", "ar"):
            data = xlsx.write(self.report, language)
            with zipfile.ZipFile(io.BytesIO(data)) as archive:
                self.assertEqual({n for n in archive.namelist() if "sheet" not in n}, {"[Content_Types].xml", "_rels/.rels", "docProps/core.xml", "xl/workbook.xml", "xl/_rels/workbook.xml.rels", "xl/styles.xml"})
                text = "".join(archive.read(n).decode() for n in archive.namelist())
            self.assertNotRegex(text, r"<f[ >]|<hyperlink|externalLink|vbaProject|TargetMode|<script|<b>bold")
            sheet = xlsx.Sheet("x", (1,), [[("=1+1", xlsx.PLAIN), ("plain", xlsx.PLAIN), (3, xlsx.PLAIN)]])
            row = "".join(sheet.xml(False, "…"))
            styles = [int(x) // 3 for x in re.findall(r' s="(\d+)"', row)]
            self.assertEqual(styles, [xlsx.GUARDED, xlsx.PLAIN, xlsx.FIGURE])
        marked = re.findall(r"<xf [^>]*xfId[^>]*>", xlsx.STYLES)
        self.assertEqual([n // 3 for n, x in enumerate(marked) if "quotePrefix" in x], [xlsx.GUARDED] * 3)

    def test_difficult_texts(self):
        texts = ["a_x0041_b", "line\r\nnext\rlast", "  blanks  ", "\x00\x1b\ufffe", "a<b>&\"'", "\ud7ff\ue000😀", "_x005F_"]
        sheet = xlsx.Sheet("x", (1,), [[(visible(t), xlsx.PLAIN)] for t in texts])
        report = replace(invented.report(3), project="A & <b>")
        sheets_ = cells(report)
        self.assertEqual(sheets_["Summary"][0][0], "Audit summary: A & <b>")
        body = "".join(sheet.xml(False, "…"))
        for text in ("a_x005F_x0041_b", "line\nnext\nlast", "  blanks  ", "[U+0000][U+001B][U+FFFE]", "a&lt;b&gt;&amp;", "_x005F_x005F_"):
            self.assertIn(f">{text}", body)

    def test_a_name_that_steers_the_text(self):
        self.assertEqual(cells(replace(invented.report(3), project="a\u202eb"))["Summary"][0], ["Audit summary: a[U+202E]b"])

    def test_the_summary_can_be_counted(self):
        for language, total in (("en", "Total"), ("ar", "المجموع")):
            row = next(r for r in cells(self.report, language)[VALUES["sheet"]["summary"][language == "ar"]] if r and r[0] == total)
            self.assertEqual([x for x in row if isinstance(x, int)], [*(self.report.total("outstanding", "severity").counts[s] for s in ("Critical", "High", "Medium", "Low")), self.report.count("outstanding")])

    def test_questions_and_kinds_are_translated(self):
        english, arabic = cells(self.report)["Findings"], cells(self.report, "ar")["الملاحظات"]
        kind, question = (english[0].index(VALUES["column"][x][0]) for x in ("type", "question"))
        for item, one, other in zip([x for x in self.report.findings for _ in x.places], english[1:], arabic[1:]):
            area, _, rest = item.type.partition("/")
            expected = tuple(f"{VALUES['owner'][area][n]}: {VALUES['difference'][rest][n]}" if rest else VALUES["type"].get(item.type, (item.type, item.type))[n] for n in (0, 1))
            self.assertEqual((one[kind], other[kind]), expected)
            self.assertEqual((one[question], other[question]), VALUES["question"][item.questions[0]])
        table = machine.Table("findings", ("question",), (("behavior, obligation",), ("",)))
        self.assertEqual([[r[0][0] for r in xlsx._sheet(table, [0], "x", Words(x)).rows[1:]] for x in ("en", "ar")],
                         [[f"{VALUES['question']['behavior'][0]}, {VALUES['question']['obligation'][0]}", ""], [f"{VALUES['question']['behavior'][1]}، {VALUES['question']['obligation'][1]}", ""]])

    def test_a_report_for_others_has_no_empty_columns(self):
        def heads(*show: str) -> dict[str, list]:
            rule = Sharing("public", "Help", tuple(s.name for s in self.report.sources), datetime(2100, 1, 1, tzinfo=timezone.utc), show)
            return {k: x[0] for k, x in cells(share(self.report, rule)).items() if k != "Summary"}
        bare = heads()
        self.assertEqual(set(bare), {"Findings", "Statements", "Sources"})
        names = {k: x[0] for k, x in VALUES["column"].items()}
        for hidden in ("owner", "detail", "impact", "fix", "reason", "cause", "evidence", "actor", "decided_at", "snapshot", "scope"):
            self.assertFalse([k for k, x in bare.items() if names[hidden] in x], hidden)
        self.assertEqual(set(heads("evidence", "open")), {"Findings", "Statements", "Evidence", "Open questions", "Sources"})
        self.assertIn(names["owner"], heads("owners")["Findings"])

    def test_the_longest_cell(self):
        cut = Words("en").text("cut cell")
        for text, whole in (("x" * xlsx.CELL, True), ("x" * (xlsx.CELL + 1), False), ("😀" * 16_383, True), ("😀" * 16_384, False), ("y" + "😀" * 16_383, True), ("yy" + "😀" * 16_383, False)):
            found = xlsx.fitted(text, cut)
            self.assertEqual(found == text, whole)
            self.assertLessEqual(len(found.encode("utf-16-le")) // 2, xlsx.CELL)
            if not whole:
                self.assertTrue(found.endswith(cut) and text.startswith(found[:-len(cut)]))
                self.assertGreater(len(found.encode("utf-16-le")) // 2, xlsx.CELL - 3)

    def test_columns_have_letters(self):
        self.assertEqual([xlsx.column(n) for n in (0, 25, 26, 51, 52, 701, 702)], ["A", "Z", "AA", "AZ", "BA", "ZZ", "AAA"])

    def test_too_many_rows(self):
        table = machine.Table("findings", ("finding",), (("x",),) * xlsx.ROWS)
        with self.assertRaisesRegex(InvalidInput, "no room for 1048576 findings"):
            xlsx._sheet(table, [0], "x", Words("en"))

    def test_direction_and_filters(self):
        for language, rtl in (("en", False), ("ar", True)):
            data = xlsx.write(self.report, language)
            with zipfile.ZipFile(io.BytesIO(data)) as archive:
                sheets_ = [archive.read(n).decode() for n in sorted(archive.namelist()) if n.startswith("xl/worksheets/")]
                book = archive.read("xl/workbook.xml").decode()
                self.assertEqual({x.date_time for x in archive.infolist()}, {(1980, 1, 1, 0, 0, 0)})
            self.assertEqual({int(x) % 3 for x in re.findall(r' s="(\d+)" t=', sheets_[0])}, {1 + rtl}, "the summary runs one way")
            self.assertEqual({'rightToLeft="1"' in x for x in sheets_}, {rtl})
            self.assertEqual(["<autoFilter" in x for x in sheets_], [False, True, True, True, True, True, True])
            self.assertEqual([x.count('state="frozen"') for x in sheets_], [0, 1, 1, 1, 1, 1, 1])
            self.assertEqual(book.count("_xlnm._FilterDatabase"), 6)
        rows = "".join(xlsx.Sheet("x", (1,), [[("سنة", 0), ("year", 0), ("12", 0)]], True).xml(False, ""))
        self.assertEqual(re.findall(r' s="(\d+)"', rows), ["2", "1", "0"])

    def test_the_same_report_gives_the_same_file(self):
        self.assertEqual(xlsx.write(self.report, "ar"), xlsx.write(self.report, "ar"))
        self.assertTrue(cells(invented.report(0))["Findings"])


class SarifTests(unittest.TestCase):
    report = invented.report(144)

    def run_of(self, report: view.Report) -> dict:
        log = json.loads(sarif.write(report))
        self.assertEqual(format_.problems(log), [])
        return log["runs"][0]

    def test_the_check_notices_mistakes(self):
        good = json.loads(sarif.write(self.report))
        def broken(change) -> list[str]:
            log = json.loads(json.dumps(good))
            change(log, log["runs"][0], log["runs"][0]["results"][0])
            return format_.problems(log)
        for change in (lambda log, run, x: log.update(version="2.0.0"), lambda log, run, x: x.update(level="fatal"), lambda log, run, x: x.update(ruleIndex=1), lambda log, run, x: x["message"].update(text="see [this](1)"),
                       lambda log, run, x: x["message"].update(text="a {0} b"), lambda log, run, x: x.update(extra=1), lambda log, run, x: x["locations"][0]["physicalLocation"]["artifactLocation"].update(uri="C:/x"),
                       lambda log, run, x: x["locations"][0]["physicalLocation"]["artifactLocation"].update(uriBaseId="none"), lambda log, run, x: x["locations"][0]["physicalLocation"]["region"].update(startLine=0),
                       lambda log, run, x: run.pop("tool"), lambda log, run, x: x["locations"][0]["physicalLocation"]["artifactLocation"].update(uri="../x")):
            self.assertNotEqual(broken(change), [])
        self.assertEqual(broken(lambda *_: None), [])

    def test_each_finding_once_with_all_its_places(self):
        for report in (self.report, invented.report(0), invented.report(24, compared=False), invented.report(24, complete=True)):
            run = self.run_of(report)
            shown = [f for f in report.findings if f.status not in ("closed", "withdrawn")]
            self.assertEqual([x["properties"]["finding"] for x in run["results"]], [f.id for f in shown])
            places = {p.id: p for p in report.places}
            for result, item in zip(run["results"], shown):
                spots = [places[p].spot for p in item.places]
                self.assertEqual([(x["physicalLocation"]["artifactLocation"]["uriBaseId"], unquote(x["physicalLocation"]["artifactLocation"]["uri"]), x["physicalLocation"]["region"]["startLine"]) for x in result["locations"]],
                                 [(s.source, s.path, s.start_line) for s in spots])
                self.assertEqual(result["level"], {"Critical": "error", "High": "error", "Medium": "warning", "Low": "note"}[item.severity])
                self.assertEqual("suppressions" in result, item.status in ("accepted", "uncompared"))
                self.assertEqual("baselineState" in result, report.since is not None)
                self.assertEqual(result["partialFingerprints"], {"kazproofFinding/v1": item.id})
            self.assertEqual(run["invocations"][0].get("toolExecutionNotifications") is None, report.complete)

    def test_what_is_not_in_the_file_is_counted(self):
        about = self.run_of(self.report)["properties"]
        count = Counter(f.status for f in self.report.findings)
        self.assertEqual(about["notInThisFile"], {"closedFindings": count["closed"], "withdrawnFindings": count["withdrawn"], "openQuestions": len(self.report.open)})
        part = select(self.report, {"severity": ["High"]})
        about = self.run_of(part)["properties"]
        self.assertEqual((about["selection"], about["leftOutBySelection"]), ({"severity": ["High"]}, dict(part.left_out)))
        self.assertGreater(about["leftOutBySelection"]["findings"], 0)

    def test_a_rule_is_as_grave_as_its_worst_finding(self):
        run = self.run_of(self.report)
        for number, rule in enumerate(run["tool"]["driver"]["rules"]):
            levels = {x["level"] for x in run["results"] if x["ruleIndex"] == number}
            self.assertEqual(rule["defaultConfiguration"]["level"], next(x for x in ("error", "warning", "note") if x in levels))

    def test_what_a_message_tells(self):
        report = replace(self.report, findings=tuple(replace(f, detail="", title="the title" if n else "a\u202eb") for n, f in enumerate(self.report.findings)))
        run, shown = self.run_of(report), [f for f in report.findings if f.status in sarif.SHOWN]
        texts = [x["message"]["text"] for x in run["results"]]
        self.assertIn("a[U+202E]b", texts[0])
        for item, text in zip(shown, texts):
            for line in item.differences:
                self.assertIn(sarif.message(" ".join(f"“{line.shown}” instead of “{line.written}”".split()))["text"], text)
        places = {p.id: p for p in report.places}
        for item, result in zip(shown, run["results"]):
            for place, spot in zip((places[p] for p in item.places), result["locations"]):
                self.assertEqual(spot["physicalLocation"]["region"].get("snippet"), {"text": visible(place.text)} if place.kind == "statement" else None)

    def test_for_an_audience(self):
        rule = Sharing("public", "Help", tuple(s.name for s in self.report.sources), datetime(2100, 1, 1, tzinfo=timezone.utc), ("conclusions", "settled"))
        run = self.run_of(share(self.report, rule))
        self.assertEqual((run["properties"]["audience"], run["properties"]["leftOutForAudience"]), ("public", ["explanations", "evidence", "remarks", "people", "owners", "scopes", "revisions", "ids", "open"]))
        self.assertTrue(run["results"] and all("partialFingerprints" not in x and "owner" not in x["properties"] for x in run["results"]))
        run = self.run_of(share(self.report, replace(rule, show=("ids", "owners"))))
        self.assertTrue(run["results"] and all(x["partialFingerprints"] == {"kazproofFinding/v1": x["properties"]["finding"]} and x["properties"]["owner"] for x in run["results"]))

    def test_changes(self):
        states = {f.since: x["baselineState"] for f, x in zip([f for f in self.report.findings if f.status not in ("closed", "withdrawn")], self.run_of(self.report)["results"])}
        self.assertEqual({k: states[k] for k in ("new", "reopened", "corrected", None)}, {"new": "new", "reopened": "new", "corrected": "updated", None: "unchanged"})

    def test_difficult_messages(self):
        self.assertEqual(sarif.message("a [b](1) {c}")["text"], r"a \[b](1) {{c}}")
        self.assertEqual(sarif.message("items[0] \\ x")["text"], "items[0] \\ x")
        self.assertEqual(sarif.message("\\ [b](1)")["text"], r"\\ \[b](1)")
        self.assertEqual(sarif.sentence("One", "", "Two.", "“three.”", "“four”"), "One. Two. “three.” “four”.")
        spot = view.Spot("guide", "a b/ü#?.md", None, None, "/x/0", 3, ("Top", "Next"))
        self.assertEqual(sarif.location(spot), {"physicalLocation": {"artifactLocation": {"uri": "a%20b/%C3%BC%23%3F.md", "uriBaseId": "guide"}}, "logicalLocations": [{"fullyQualifiedName": "/x/0"}, {"fullyQualifiedName": "Top > Next"}, {"fullyQualifiedName": "page 3"}]})
        self.assertEqual(sarif.location(view.Spot("guide", "")), {"logicalLocations": [{"fullyQualifiedName": "guide"}]})


class RealTests(test_report.Cases):
    def test_a_real_state(self):
        report = self.changed()
        run = json.loads(sarif.write(report))
        self.assertEqual(format_.problems(run), [])
        texts = [x["message"]["text"] for x in run["runs"][0]["results"]]
        self.assertTrue(any(x.startswith("The evidence contradicts it: “Records on the Regulated plan are kept for 30 days.” ") for x in texts), texts)
        found = cells(report)
        self.assertEqual({r[0] for r in found["Findings"][1:]}, {f.id for f in report.findings})
        self.assertEqual(self.run_json("report", self.config, "--format", "xlsx", "--format", "sarif", "--in", "ar")["artifacts"], ["report.ar.xlsx", "report.sarif"])


if __name__ == "__main__":
    unittest.main()
