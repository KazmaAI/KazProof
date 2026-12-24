"""What every format of a report says about one place: in words for people, and exactly for programs and for those who look it up."""
from __future__ import annotations

import csv
import io
import json
from pathlib import Path
import re
from typing import Any
import unicodedata
import zipfile

from kazproof.extract.pdf import read_pdf
from support import typeface

FORMATS = ("html", "markdown", "pdf", "xlsx", "json", "jsonl", "csv", "sarif")


def bare(text: str) -> str:
    """Without what a format sets by itself: tags, blanks, and marks of direction or of code."""
    text = unicodedata.normalize("NFC", re.sub(r"<(?:/|[a-z])[^>]*>", "", text))
    return re.sub("[\u2066-\u2069\u200b-\u200f\\\\`\\s]+", "", text)


def workbook(path: Path) -> list[str]:
    """The text of each sheet, the summary first."""
    with zipfile.ZipFile(path) as archive:
        names = sorted((x for x in archive.namelist() if x.startswith("xl/worksheets/")), key=lambda x: int(re.sub(r"\D", "", x)))
        return [archive.read(x).decode("utf-8") for x in names]


def check(case: Any, occurrence: str, path: str, page: int, pointer: str, words: dict[str, str]) -> None:
    """`words` say in each language where the statement stands. Its finding names the place in words, and the list of statements names the exact one as well."""
    folder, exact = case.base / "out", f"page {page} {pointer}"
    fonts = [x for font in typeface.save(case.base) for x in ("--font", font)]
    case.cli("report", case.config, "--output", folder, "--in", "en", "--in", "ar", *fonts, *(x for name in FORMATS for x in ("--format", name)), code=None)
    [root] = {x.parent for x in folder.rglob("report.json")}
    read = lambda name: (root / name).read_text(encoding="utf-8-sig")  # noqa: E731
    for language, said in words.items():
        comma = "، " if language == "ar" else ", "
        shown = {name: read(f"report.{language}.{name}") for name in ("html", "md")} | {"pdf": read_pdf((root / f"report.{language}.pdf").read_bytes()).text}
        for name, text in shown.items():
            with case.subTest(name, language=language):
                text = bare(text)
                case.assertIn(bare(f"{path}{comma}{said}"), text)
                case.assertIn(bare(f"{path}{comma}{said} ({exact})"), text)
        with case.subTest("xlsx", language=language):
            sheets = workbook(root / f"report.{language}.xlsx")[1:]  # The summary in front counts places and names none, as the brief report does.
            case.assertEqual(sum(f">{exact}<" in x for x in sheets), 2)  # findings and statements
    spots = {"json": next(x["spot"] for x in json.loads(read("report.json"))["places"] if x["id"] == occurrence),
             "jsonl": next(x["spot"] for x in map(json.loads, read("report.jsonl").splitlines()) if x.get("id") == occurrence)}
    for name, spot in spots.items():
        with case.subTest(name):
            case.assertEqual((f"{spot['source']}/{spot['path']}", spot["page"], spot["pointer"], spot["start_line"]), (path, page, pointer, None))
    with case.subTest("csv"):
        [row] = csv.DictReader(io.StringIO(read("findings.csv")))
        case.assertIn(exact, row.values())
    with case.subTest("sarif"):
        [found] = json.loads(read("report.sarif"))["runs"][0]["results"]
        [place] = found["locations"]
        case.assertTrue(path.endswith(place["physicalLocation"]["artifactLocation"]["uri"]))
        case.assertEqual([x["fullyQualifiedName"] for x in place["logicalLocations"] if x["fullyQualifiedName"] in (pointer, f"page {page}")], [pointer, f"page {page}"])
