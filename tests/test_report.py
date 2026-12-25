"""One view of the state, its machine formats and the folder that they are written to."""
from __future__ import annotations

from collections import Counter
from collections.abc import Callable
import copy
import csv
from dataclasses import replace
import hashlib
import io
import json
import os
from pathlib import Path
import random
import re
import shutil
import subprocess
import sys
from typing import Any, get_args
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests")]

from kazproof.app import projecting
from kazproof.app.auditing import evaluated
from kazproof.domain import records as r
from kazproof.domain.errors import InvalidInput, KazProofError, UnsupportedSchema
from kazproof.domain.wire import canonical
from kazproof.project import load_project
from kazproof.report import compose, document, machine, pages, view
from kazproof.report.compose import Composer
from kazproof.report.document import Code
from kazproof.report.select import select
from kazproof.storage import folder
from kazproof.storage.store import Store
from support import reference, reported
from support.project import ProjectCase, source_toml
from test_decisions import RetentionCase
from test_release import SCENARIOS, ReleaseCase


class Cases(ReleaseCase):
    """The release after the product changed: findings for several sides, some at more than one place."""

    def setUp(self):
        super().setUp()
        self.prepare()
        self.frozen = self.result("baseline", "freeze", self.config, "--reason", "Before the change")["baseline"]["id"]

    def view(self, *args: str) -> view.Report:
        return view.from_wire(self.result("report", self.config, *args)["report"])

    def files(self, where: str = "reports") -> dict[str, bytes]:
        return {p.name: p.read_bytes() for p in (self.root / where).iterdir()}

    def changed(self) -> view.Report:
        self.step(SCENARIOS["the Regulated plan gets 14 days as well"])
        return self.view()


class ConstantTests(unittest.TestCase):
    def test_lists_name_every_value_of_their_type(self):
        for listed, kind in ((r.OWNERS, r.Owner), (r.QUESTIONS, r.Question), (r.SEVERITIES, r.Severity), (r.STATUSES, r.FindingStatus), (view.OPEN_KINDS, view.OpenKind), (view.SINCE, view.Since)):
            self.assertEqual(listed, get_args(kind))
        self.assertLess(set(r.CLOSED), set(r.IDLE))
        self.assertLess(set(r.IDLE), set(r.STATUSES))
        self.assertEqual(set(machine.ROWS), set(view.TABLES))


class ViewTests(Cases):
    def test_a_finding_leads_to_its_places_and_evidence(self):
        report = self.changed()
        proofs, answers, places = ({x.id: x for x in t} for t in (report.proofs, report.answers, report.places))
        wrong = [f for f in report.findings if f.outstanding and "behavior" in f.questions]
        self.assertTrue(wrong)
        for item in wrong:
            self.assertEqual({answers[a].verdict for a in item.answers}, {"contradicted"})
            for answer in (answers[a] for a in item.answers):
                self.assertTrue(answer.evidence)
                self.assertIn(places[answer.place].spot.source, answer.rests_on)
                self.assertLessEqual({proofs[e].spot.source for e in answer.evidence}, set(answer.rests_on))
                self.assertEqual((places[answer.place].stated, proofs[answer.evidence[0]].observed), (view.Value("number", "30", "day"), view.Value("number", "14", "day")))
                self.assertEqual((answer.before, [s.status for s in answer.history]), ("supported", ["supported", "contradicted"]))
        self.assertGreater(report.count("affected"), 0)
        self.assertEqual({f.since for f in wrong}, {"new"})

    def test_a_difference_names_both_texts(self):
        self.step(SCENARIOS["the Arabic version lets all users delete"])
        report = self.view()
        item = next(f for f in report.findings if f.outstanding and f.owner == "translation")
        self.assertIn("المستخدمين", " ".join(d.shown for d in item.differences))
        self.assertTrue(all(d.place in item.places and d.told for d in item.differences))
        self.assertEqual({p.kind for p in report.places if p.id in item.places}, {"version"})

    def test_two_findings_about_one_page_keep_apart(self):
        page = self.root / "guide" / "ar" / "keep.md"
        page.write_text(page.read_text(encoding="utf-8").replace("تُحفظ السجلات لمدة 30 يومًا.", "تُحفظ السجلات لمدة 20 يومًا.").rpartition("تُحفظ")[0], encoding="utf-8", newline="\n")
        self.cli("watch", self.config, code=None)
        found = {f.type: {d.kind for d in f.differences} for f in self.view().findings if f.owner == "translation"}
        self.assertEqual(found, {"translation/value": {"value"}, "translation/missing": {"missing"}})

    def test_open_findings_come_first(self):
        self.changed()
        self.step(SCENARIOS["the Arabic version lets all users delete"])
        self.assertTrue(self.view().findings)
        reference.apply(self.root, {"name": "back", "replace": [{**x, "old": x["new"], "new": x["old"]} for x in SCENARIOS["the Regulated plan gets 14 days as well"]["replace"]]})
        with Store.open(load_project(self.config).state) as opened, opened.change("test", actor="sam") as change:
            for number, item in enumerate(list(opened.heads("finding"))):
                change.save(replace(item, severity=r.SEVERITIES[3 - number % 4], **({"status": "withdrawn", "reason": "Not needed"} if number in (1, 2, 3) else {})))
        rows = [(not f.outstanding, r.SEVERITIES.index(f.severity)) for f in reported.reconcile(self, self.config).findings]
        self.assertEqual(rows, sorted(rows))
        self.assertEqual(sum(closed for closed, _ in rows), 3)
        self.assertGreater(len({severity for closed, severity in rows if not closed}), 1)
    def test_what_happened_since_the_baseline(self):
        self.assertEqual(self.view().total("changes", "since").counts, {})
        self.assertEqual(self.changed().total("changes", "since").counts, {"new": len([f for f in self.view().findings if f.outstanding])})
        self.cli("baseline", "freeze", self.config, "--reason", "The product changed")
        self.assertEqual(self.view().total("changes", "since").counts, {}, "the newest baseline already knows them")
        reference.apply(self.root, {"name": "back", "replace": [{**x, "old": x["new"], "new": x["old"]} for x in SCENARIOS["the Regulated plan gets 14 days as well"]["replace"]]})
        self.cli("watch", self.config, code=None)
        fixed = self.view()
        self.assertEqual({f.id for f in fixed.findings if f.since}, {f.id for f in fixed.findings if f.status == "awaiting_verification"})
        self.assertEqual(fixed.total("changes", "since").counts, {"corrected": 7})
        self.assertEqual((fixed.total("outstanding", "status").counts), {"awaiting_verification": 7, "open": 6}, "nobody has verified the correction")
        self.assertIsNone(self.view("--baseline", self.frozen).since, "nothing is known before the first one")
        self.assertEqual(self.view("--compared-with", self.frozen).total("changes", "since").counts, {"new": 6, "passed": 7}, "seven came and went after that state")
        self.assertIsNone(self.view("--compared-with", "none").since)

    def test_a_baseline_shows_its_own_time(self):
        before = self.view()
        kept = self.view("--baseline", self.frozen)
        self.assertEqual((kept.baseline.id, kept.since), (self.frozen, None))
        self.assertEqual(replace(kept, baseline=None), view.counted(replace(before, since=None, answers=tuple(replace(a, before=None) for a in before.answers))))
        self.changed()
        self.assertEqual(self.view("--baseline", self.frozen), kept, "later changes do not reach it")
        self.assertNotEqual(self.view().findings, kept.findings)

    def test_a_damaged_baseline_is_not_shown(self):
        with Store.open(load_project(self.config).state, readonly=True) as opened:
            blob = opened.blobs.path(next(e.blob for e in projecting.manifest_of(opened, opened.get(opened.get(self.frozen).snapshots[0])).entries if e.blob))
        blob.write_bytes(b"other")
        self.cli("report", self.config, "--baseline", self.frozen, code=2)
        self.assertIn("the baseline cannot be shown", self.stderr)

    def test_a_large_report_is_written_row_by_row(self):
        """The rows of a hundred thousand questions were in memory as records, as plain values, as text and as bytes at once."""
        self.changed()
        found, html = self.view(), pages.html
        self.assertEqual(view.encoded(found), view.dumps(found).encode("utf-8"))
        self.assertEqual(view.checksum(found), hashlib.sha256(canonical(view.to_wire(found)).encode("utf-8")).hexdigest())
        bare = replace(found, name="Another name", shown_to=("team",), causes=(), open=(), shared=None)
        self.assertEqual((view.encoded(bare), view.checksum(bare)), (view.dumps(bare).encode("utf-8"), hashlib.sha256(canonical(view.to_wire(bare)).encode("utf-8")).hexdigest()))
        for language in ("en", "ar"):
            self.assertEqual(pages.stored(found, [language]), {k: v.encode("utf-8") for k, v in pages.html(found, [language]).items()})
            large = [b.rows for b in Composer(found, language).detailed().blocks if isinstance(b, document.Table) and isinstance(b.rows, document.Later)]
            self.assertGreater(len(large), 1)
            for rows in large:
                self.assertEqual([dict(x) for x in document.marked(rows)], [dict(x.tags) for x in rows])
                self.assertEqual((len(rows), rows[0], [*rows[1:3]]), (len([*rows]), next(iter(rows)), [*rows][1:3]))
        with patch.object(view, "dumps", side_effect=AssertionError), patch.object(pages, "html", lambda *args: html(*args) if len(args) == 3 else self.fail("as one text")):
            self.cli("report", self.config, "--format", "json", "--format", "html", code=None)
        real, seen = view.to_wire, []
        with patch.object(view, "to_wire", lambda report: seen.append(len(report.places)) or real(report)):
            view.encoded(found)
        self.assertEqual(seen, [0], "never all rows at once")

    def test_a_restored_copy_gives_the_same_bytes(self):
        self.changed()
        self.cli("report", self.config, "--format", "json", "--format", "jsonl", "--format", "csv")
        first = self.files()
        self.cli("workspace", "backup", self.config, self.base / "copy")
        shutil.rmtree(self.root / "reports")
        shutil.rmtree(self.root / ".kazproof")
        self.cli("workspace", "restore", self.config, self.base / "copy")
        self.cli("report", self.config, "--format", "csv", "--format", "jsonl", "--format", "json")
        self.assertEqual(self.files(), first)

    def test_another_process_gives_the_same_bytes(self):
        """Python shuffles its sets anew in every process. A cause with places in two languages was marked with them in either order."""
        self.changed()
        self.cli("group", "list", self.config)
        for item in self.result("group", "list", self.config)["proposals"]:
            self.cli("group", "confirm", self.config, item["id"], "--reason", "The product changed", "--actor", "rana")
        self.assertTrue(any(len({p.language for p in self.view().places if p.id in f.places}) > 1 for f in self.view().findings) or len(self.view().causes) > 1)
        found = set()
        for seed in range(1, 6):
            subprocess.run([sys.executable, "-B", "-m", "kazproof", "report", str(self.config), "--format", "html"], check=True, capture_output=True, env={**os.environ, "PYTHONHASHSEED": str(seed), "PYTHONPATH": str(ROOT / "src")})
            found.add(hashlib.sha256((self.root / "reports" / "report.en.html").read_bytes()).hexdigest())
        self.assertEqual(len(found), 1)

    def test_only_a_state_that_still_holds_is_shown(self):
        reference.apply(self.root, SCENARIOS["the Regulated plan gets 14 days as well"])
        self.view()  # Nobody has read the changed file yet, and the report names the revision that it speaks of.
        self.cli("snapshot", self.config, code=None)
        self.cli("report", self.config, code=2)
        self.assertIn("run kazproof watch or kazproof audit first", self.stderr)
        self.cli("watch", self.config, code=None)
        self.view()

    def test_a_report_changes_nothing(self):
        def state() -> dict[str, str]:
            return {str(p.relative_to(self.root)): hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(self.root.rglob("*")) if p.is_file() and "reports" not in p.parts}
        before = state()
        self.cli("report", self.config, "--format", "json", "--format", "csv")
        self.view("--language", "ar")
        self.assertEqual(state(), before)


class EmptyTests(ProjectCase):
    def test_nothing_was_evaluated(self):
        root = reference.copy(self.base / "sample")
        config = root / "project.toml"
        self.cli("report", config, code=2)
        self.cli("init", config)
        self.cli("report", config, code=2)
        self.assertIn("run kazproof audit first", self.stderr)

    def test_a_workspace_without_statements(self):
        root = reference.copy(self.base / "sample")
        config = root / "project.toml"
        self.cli("init", config)
        self.cli("snapshot", config)
        self.cli("audit", config, code=None)
        self.cli("report", config, "--format", "csv", "--format", "jsonl")
        report = reported.reconcile(self, config)
        self.assertEqual([report.count(t) for t in ("findings", "outstanding", "affected", "answers")], [0] * 4)
        rows = list(csv.reader(io.StringIO((root / "reports" / "findings.csv").read_text(encoding="utf-8-sig"))))
        self.assertEqual(len(rows), 1, "only the names of the columns")


class UnknownTests(ProjectCase):
    """A report never looks complete while something was not read."""

    def told(self) -> tuple[bool, list[tuple[str, str]]]:
        report = reported.reconcile(self, self.config)
        code = json.loads(self.cli("audit", self.config, "--no-snapshot", "--json", code=None))
        self.assertEqual(report.complete, code["completeness"] == "complete")
        return report.complete, [(o.kind, o.detail) for o in report.open if o.kind == "gap" or o.detail == "never_read"]

    def test_a_source_that_was_never_read(self):
        self.write("docs/a.md", "# A\n")
        self.write("more/b.md", "# B\n")
        self.configure(source_toml("docs"), source_toml("more"))
        self.cli("init", self.config)
        self.cli("snapshot", self.config, "--source", "docs")
        self.cli("audit", self.config, "--no-snapshot", code=3)
        self.assertEqual(self.told(), (False, [("unread", "never_read"), ("gap", "no_snapshot")]))
        self.cli("audit", self.config, code=3)
        self.assertEqual(self.told(), (False, [("unread", "never_read")] * 2))

    def test_nothing_was_examined(self):
        """The reader learns why the report is empty and yet incomplete. One statement is enough to end that."""
        self.write("docs/a.md", "Records are kept for 30 days.\n")
        self.write("more/b.md", "# B\n")
        self.configure(source_toml("docs"), source_toml("more"))
        self.cli("init", self.config)
        self.cli("audit", self.config, code=3)
        self.assertEqual([(o.spot.source, o.kind) for o in reported.reconcile(self, self.config).open], [("docs", "unread"), ("more", "unread")])
        self.cli("report", self.config, "--format", "html", "--in", "en", "--in", "ar", code=None)
        for tag, words in (("en", "No statement of this source is known"), ("ar", "لا تُعرف أي عبارة من هذا المصدر")):
            page, = (self.base / "reports").rglob(f"report.{tag}.html")
            self.assertIn(words, page.read_text(encoding="utf-8").replace("<wbr>", ""))
        self.cli("extract", self.config)
        self.cli("audit", self.config, code=None)
        self.assertEqual([o.detail for o in reported.reconcile(self, self.config).open if o.detail == "never_read"], [])

    def test_documents_that_nobody_read_keep_every_format_from_saying_complete(self):
        """A plain `audit` compares the versions of a page and reads no statement. The window called this incomplete, and each report called it complete."""
        shutil.copytree(ROOT / "examples/journey", self.base, dirs_exist_ok=True, ignore=shutil.ignore_patterns(".kazproof", "project.toml"))
        self.config.write_bytes((ROOT / "examples/journey/project.toml").read_bytes())
        self.cli("init", self.config)
        self.assertEqual(self.result("audit", self.config, code=1)["state"]["waiting_pages"], 3)

        def said() -> dict[str, object]:
            """What each command, page, report and format says about the same check."""
            status, told = self.run_json("status", self.config, code=None), self.cli("status", self.config, code=None)
            shown = self.result("report", self.config, code=None)["report"]
            lines = {x: "The audit is incomplete." not in self.cli(x, self.config, code=None) for x in ("report", "dashboard")}
            self.cli("report", self.config, *(y for x in ("html", "markdown", "sarif") for y in ("--format", x)), "--in", "en", "--in", "ar", code=None)
            texts = {p.name: p.read_text(encoding="utf-8").replace("<wbr>", "") for p in (self.base / "reports").rglob("*.*")}
            for tag, words in (("en", "The audit is complete."), ("ar", "التدقيق مكتمل.")):
                lines |= {name: words in text for name, text in texts.items() if f".{tag}." in name and name.startswith(("report", "dashboard"))}
            self.assertGreater(len(lines), 5, sorted(texts))
            notes = json.loads(texts["report.sarif"])["runs"][0]["invocations"][0]
            return {**lines, "sarif": "toolExecutionNotifications" not in notes, "status": status["result"]["reach"] == "complete", "status ended": status["completeness"] == "complete", "status told": "\nIncomplete." not in told, "view": view.from_wire(shown).whole}
        self.assertEqual({k: v for k, v in said().items() if v}, {})
        self.cli("compare", self.config, code=None)
        for item in self.result("next", self.config, "--limit", "10", code=None)["items"]:
            if item["id"].startswith("comparison:"):
                self.cli("review", "dismiss", self.config, item["id"], "--reason", "Settled elsewhere", "--actor", "rana")
        self.cli("audit", self.config, code=None)
        state = self.result("audit", self.config, code=None)["state"]
        self.assertEqual(state["waiting_pages"], 0)
        told = said()
        self.assertEqual(len(set(told.values())), 1, told)  # Whatever is still open then, all of them say the same.

    def test_an_empty_source_was_not_examined_either(self):
        """A source without a capture has its own reason and is not told twice."""
        for name in ("docs", "more"):
            (self.base / name).mkdir()
        self.configure(source_toml("docs"), source_toml("more"))
        self.cli("init", self.config)
        self.cli("snapshot", self.config, "--source", "docs")
        self.cli("audit", self.config, "--no-snapshot", code=3)
        self.assertEqual(self.told(), (False, [("unread", "never_read"), ("gap", "no_snapshot")]))
        self.cli("audit", self.config, code=3)
        self.assertEqual(self.told(), (False, [("unread", "never_read")] * 2))

    def test_a_file_that_was_not_read(self):
        self.write("docs/a.md", "# A\n")
        self.write("docs/b.md", "word " * 1000)
        self.configure(source_toml("docs", extra="max_file_bytes = 1024"))
        self.cli("init", self.config)
        self.cli("audit", self.config, code=3)
        self.assertEqual(self.told(), (False, [("unread", "never_read"), ("gap", "too_large")]))


class StatusTests(RetentionCase):
    def test_each_status_stays_apart(self):
        """Withdrawn, accepted and closed findings are no open work and no corrections either."""
        self.decide()
        store = lambda **how: Store.open(load_project(self.config).state, **how)  # noqa: E731
        with store() as opened, opened.change("test", actor="sam") as change:
            first = next(iter(opened.heads("finding")))
            for number, status in enumerate(s for s in r.STATUSES if s != "open"):
                change.save(replace(first, id=f"finding:{number}", rev=1, status=status, reason="Somebody said so", severity=r.SEVERITIES[number % 4]))
        with store(readonly=True) as opened:
            report = reported.current(opened)
            self.assertEqual(report.total("findings", "status").counts, dict.fromkeys(sorted(r.STATUSES), 1))
            self.assertEqual(report.total("outstanding", "status").counts, dict.fromkeys(sorted(set(r.STATUSES) - set(r.IDLE)), 1))
            self.assertEqual(report.count("affected"), len(r.STATUSES) - len(r.IDLE))
            for status in r.STATUSES:
                self.assertEqual([f.status for f in select(report, {"status": [status]}).findings], [status])
            earlier = projecting.Frame(opened, evaluated(opened), "x", r.Baseline(id="baseline:1", rev=1, project=opened.project, snapshots=(), label="audit", manifest="0" * 64, created_at="2027-01-01T00:00:00Z", engine="x", policy="0" * 64))
            self.assertEqual(reported.current(opened, earlier).total("changes", "since").counts, {})

    def test_a_cause_keeps_only_the_findings_that_are_shown(self):
        self.decide()
        with Store.open(load_project(self.config).state) as opened, opened.change("test", actor="sam") as change:
            first = next(iter(opened.heads("finding")))
            other = replace(first, id="finding:other", rev=1, severity="Low")
            change.save(other)
            both = r.Cause(id="cause:one", rev=1, project=opened.project, title="Same setting", mechanism="The default changed", remedy="Decide what is right", owner="product", members=(first.id, other.id))
            change.save(both)
            for item in (first, other):
                change.save(replace(item, cause=both.id))
        with Store.open(load_project(self.config).state, readonly=True) as opened:
            report = reported.current(opened)
        self.assertEqual(report.causes[0].findings, (first.id, other.id))
        part = select(report, {"severity": ["Low"]})
        self.assertEqual([(c.id, c.findings) for c in part.causes], [("cause:one", (other.id,))])
        self.assertEqual(part.total("findings", "cause").counts, {"cause:one": 1})
        self.assertEqual(select(report, {"severity": ["Critical"]}).causes, ())

    def test_who_said_what_and_when(self):
        """Only the words of people are marked. An audit without permission to show them has to know which they are."""
        self.decide()
        self.write("product/settings.toml", "[retention]\ndays = 15\n")
        self.decide()
        report = reported.reconcile(self, self.config)
        answer = next(a for a in report.answers if a.question == "behavior")
        self.assertEqual([(s.status, s.person) for s in answer.history], [("contradicted", False), ("contradicted", False)], "another reason for the same answer")
        self.assertEqual({a.history for a in report.answers if a.question != "behavior"}, {()}, "nothing else happened to them")
        self.assertEqual({(f.person, f.history) for f in report.findings}, {(False, ())})
        self.person("behavior", "supported")
        with Store.open(load_project(self.config).state) as opened, opened.change("test", actor="sam") as change:
            found = next(iter(opened.heads("finding")))
            change.save(replace(found, status="withdrawn", reason="It was a misunderstanding"))
        report = reported.reconcile(self, self.config)
        answer, item = next(a for a in report.answers if a.question == "behavior"), report.findings[0]
        self.assertEqual([(s.status, s.actor, s.person) for s in answer.history][-1], ("supported", "sam", True))
        self.assertEqual((answer.basis, answer.actor), ("reviewed", "sam"))
        self.assertEqual((item.person, item.reason, item.since), (True, "It was a misunderstanding", None))
        self.assertEqual((item.history[0].status, item.history[0].person), ("open", False))
        self.assertEqual((item.history[-1].status, item.history[-1].actor, item.history[-1].person), ("withdrawn", "sam", True))
        self.assertTrue(all(s.at for s in (*item.history, *answer.history)))

    def test_a_correct_statement_that_is_gone(self):
        self.write("product/settings.toml", "[retention]\ndays = 30\n")
        self.assertEqual(self.decide(code=None)["behavior"], "supported")
        self.write("help/guide.md", "# Guide\n\nNothing is promised.\n")
        self.cli("watch", self.config, code=None)
        self.cli("review", "remove", self.config, "occ:retention.1", "--reason", "The sentence was deleted", "--actor", "sam", code=None)
        report = reported.reconcile(self, self.config)
        self.assertEqual([p.id for p in report.places if p.spot.source == "help"], [], "no finding needs it")

    def test_a_statement_that_is_gone(self):
        """It is listed only where a finding still needs it, and it is never counted among the places."""
        self.assertEqual(self.decide()["behavior"], "contradicted")
        self.write("help/guide.md", "# Guide\n\nNothing is promised.\n")
        self.cli("watch", self.config, code=None)
        report = reported.reconcile(self, self.config)
        gone = [p for p in report.places if p.standing == "removed"] or [p for p in report.places if p.found == "missing"]
        self.assertTrue(gone)
        self.cli("review", "remove", self.config, gone[0].id, "--reason", "The sentence was deleted", "--actor", "sam", code=None)
        report = reported.reconcile(self, self.config)
        self.assertEqual({p.standing for p in report.places if p.id == gone[0].id}, {"removed"})
        self.assertNotIn(gone[0].id, {row[0] for t in machine.tables(report) if t.name == "statements" for row in t.rows})
        self.assertIn(gone[0].id, {row[t.columns.index("place")] for t in machine.tables(report) if t.name == "findings" for row in t.rows})
        self.assertNotIn(gone[0].id, {p.id for p in select(report, {"severity": ["Critical"]}).places}, "nothing needs it any more")

    def test_what_a_status_means_after_an_earlier_state(self):
        for before, now, told in ((None, "open", "new"), (None, "deferred", "new"), (None, "withdrawn", "passed"), (None, "awaiting_verification", "passed"), ("open", "open", None), ("open", "triaged", None),
                                  ("closed", "open", "reopened"), ("withdrawn", "triaged", "reopened"), ("awaiting_verification", "open", "reopened"), ("open", "awaiting_verification", "corrected"),
                                  ("awaiting_verification", "closed", "closed"), ("open", "withdrawn", "withdrawn"), ("open", "accepted", "accepted"), ("closed", "closed", None), ("accepted", "withdrawn", "withdrawn")):
            self.assertEqual(projecting._since(before, now), told, (before, now))


NUMBERS = {41: "product", 42: "product", 43: "product-1", 44: "product-1", 45: "policy", 51: "guide", 52: "guide", 53: "guide", 54: "guide", 55: "guide", 56: "guide", 61: "site", 62: "site", 63: "site", 64: "site", 65: "site", 66: "site",
           71: "guide-1", 46: "product", 47: "policy", 57: "guide", 67: "site"}
LINES = {"en": ("Records are kept for {} days.", "Records on the Regulated plan are kept for {} days."), "ar": ("تُحفظ السجلات لمدة {} يومًا.", "تُحفظ السجلات في الخطة المنظَّمة لمدة {} يومًا."),
         "fr": ("Les données sont conservées pendant {} jours.", "Les données de la formule Réglementée sont conservées pendant {} jours.")}


class Origins(ProjectCase):
    """Each source states numbers that no other one does."""

    plus = 0  # is added to each number, for tests that look for it among other numbers

    def number(self, path: str, old: int, new: int) -> None:
        file = self.root / path
        text = file.read_text(encoding="utf-8")
        self.assertEqual(text.count(str(old)), 1, path)
        file.write_text(text.replace(str(old), str(new)), encoding="utf-8", newline="\n")

    def setUp(self):
        super().setUp()
        self.root = reference.copy(self.base / "origins", "one-release")
        self.config = self.root / "project.toml"
        claims = [(self.root / "claims.toml").read_text(encoding="utf-8").partition("[[claims]]")[0]]
        for folder_, default, regulated in (("product", 41, 42), ("product-1", 43, 44)):
            self.number(f"{folder_}/settings.toml", 30, self.plus + default)
            self.number(f"{folder_}/plans.json", 30, self.plus + regulated)
        self.number("policy/support.md", 30, self.plus + 45)
        claims[0] = claims[0].replace("kept for 30 days", f"kept for {self.plus + 45} days")
        places = [("guide", f"{lang}/keep.md", lang, 51 + 2 * n, 52 + 2 * n) for n, lang in enumerate(LINES)] + [("site", f"{lang}/keep/index.html", lang, 61 + 2 * n, 62 + 2 * n) for n, lang in enumerate(LINES)]
        for source, path, lang, *numbers in [*places, ("guide-1", "en/keep.md", "en", 71)]:
            file = self.root / source / path
            text = file.read_text(encoding="utf-8")
            for line, value, proofs in zip(LINES[lang], numbers, (["default-days" if source != "guide-1" else "version-1-days"], ["regulated-days", "regulated-duty"])):
                self.assertEqual(text.count(line.format(30)), 1, (path, line))
                value += self.plus
                text = text.replace(line.format(30), line.format(value))
                about = 'question = "behavior"' if len(proofs) == 1 else 'scope = { plan = "regulated" }\nquestions = ["behavior", "obligation"]'
                claims.append(f'[[claims]]\nid = "c{value}"\ntext = "{line.format(value)}"\nlanguage = "{lang}"\nsubject = "retention.days"\noperator = "eq"\nvalue = {value}\nunit = "day"\n{about}\n'
                              f'evidence = {json.dumps(proofs)}\n[[claims.occurrences]]\nsource = "{source}"\npath = "{path}"\n')
            file.write_text(text, encoding="utf-8", newline="\n")
        self.claims = "\n".join(claims)
        self.cli("init", self.config)
        self.cli("snapshot", self.config)
        self.record()

    def record(self) -> None:
        (self.root / "claims.toml").write_text(self.claims, encoding="utf-8", newline="\n")
        self.cli("claims", self.config, self.root / "claims.toml", code=None)
        self.cli("watch", self.config, code=None)

    def checked(self, *seen: str) -> view.Report:
        """Every text with a number names the source of the number. The numbers of the sources in `seen` have to appear somewhere outside of them."""
        report = reported.reconcile(self, self.config)
        found: set[str] = set()

        def check(own: str | None, rests: tuple[str, ...], *texts: str) -> None:
            for text in texts:
                for number in {int(n) for n in re.findall(r"(?<!\d)\d\d(?!\d)", text)} & NUMBERS.keys():
                    self.assertIn(NUMBERS[number], rests, text)
                    found.update({NUMBERS[number]} - {own})
        spots = {p.id: p.spot.source for p in report.places}
        for p in report.places:
            check(p.spot.source, p.rests_on, p.text, p.stated.value if p.stated else "")
        for p in report.proofs:
            self.assertIn(p.spot.source, p.rests_on)
            check(p.spot.source, p.rests_on, p.excerpt, p.observed.value if p.observed else "", *p.limitations)
        for a in report.answers:
            check(spots[a.place], a.rests_on, a.reason, *(s.reason for s in a.history))
        for f in report.findings:
            check(None, f.rests_on, f.title, f.detail, f.impact, f.fix, f.reason, *(s.reason for s in f.history), *(x for d in f.differences for x in (d.told, d.written, d.shown)))
        for o in report.open:
            check(o.spot.source, o.rests_on, o.text, o.reason, o.detail)
        self.assertLessEqual(set(seen), found)
        return report

    def rests(self, report: view.Report, place: str, question: str) -> set[str]:
        places = {p.id: p.spot.label().partition(":")[0] for p in report.places}
        found = {a.rests_on for a in report.answers if (places[a.place], a.question) == (place, question)}
        self.assertTrue(found, (place, question))
        return set().union(*found)


class OriginTests(Origins):
    """Wherever such a number appears, its source has to be named."""

    def test_every_number_has_its_source(self):
        report = self.checked("product", "product-1", "policy", "guide", "site")
        self.assertEqual(self.rests(report, "guide/fr/keep.md", "translation"), {"guide"})
        self.assertEqual(self.rests(report, "guide/fr/keep.md", "publication"), {"guide", "site"})
        self.assertEqual(self.rests(report, "guide-1/en/keep.md", "behavior"), {"guide-1", "product-1"})
        self.assertEqual(self.rests(report, "site/en/keep/index.html", "behavior"), {"site", "product", "policy"})
        self.number("product/plans.json", 42, 46)
        self.number("policy/support.md", 45, 47)
        self.cli("watch", self.config, code=None)
        self.checked("product", "product-1", "policy", "guide", "site")

    def test_removed_links_still_count(self):
        """The history quotes what a statement was compared with before."""
        self.claims = self.claims.replace('"regulated-days", "regulated-duty"', '"regulated-days"').replace('evidence = ["default-days"]', 'evidence = ["version-1-days"]')
        self.record()
        report = self.checked("product", "product-1")
        self.assertEqual(self.rests(report, "site/en/keep/index.html", "behavior"), {"site", "product", "product-1", "policy"})

    def test_a_selector_that_moves_to_another_source(self):
        self.claims = self.claims.replace('id = "default-days"\nsource = "product"', 'id = "default-days"\nsource = "product-1"')
        self.record()
        report = self.checked("product-1")
        self.assertEqual({p.spot.source for p in report.proofs if p.observed == view.Value("number", "41", "day")} - {"product"}, set())
        self.assertLessEqual({"product", "product-1"}, self.rests(report, "guide/en/keep.md", "behavior"))

    def test_a_link_that_no_reason_cites(self):
        """The answer about the product only names it: the policy answers another question."""
        self.claims = self.claims.replace('source = "policy"\npath = "support.md"\nquote = "Records on the Regulated plan are kept for 45 days."', 'source = "guide-1"\npath = "en/keep.md"\nquote = "Records are kept for 71 days."')
        self.record()
        self.assertEqual(self.rests(self.checked(), "guide/en/keep.md", "behavior"), {"guide", "guide-1", "policy", "product"})

    def test_whatever_a_record_cites_counts(self):
        """Not only what the program itself would have linked."""
        def save(*items: r.Record) -> None:
            with Store.open(load_project(self.config).state) as opened, opened.change("test", actor="sam") as change:
                for item in items:
                    change.save(item)
        with Store.open(load_project(self.config).state, readonly=True) as opened:
            places = {f"{o.source[7:]}/{o.path}": o for o in opened.heads("occurrence") if o.method == "translation"}
            answers = {place: next(d for d in opened.heads("decision") if d.question == "translation" and d.occurrence.startswith(o.id + "@")) for place, o in places.items()}
            other = next(d for d in opened.heads("decision") if "guide-1" in opened.get(opened.get(d.occurrence).id).source)
            seen = replace(opened.get(other.evidence[0]), id="evidence:bare", rev=1, dependencies={})
            findings = [f for f in opened.heads("finding") if f.owner == "translation"]
            run, pages_ = opened.runs()[0].id, [e.snapshot for e in map(opened.get, answers["guide/fr/delete.md"].evidence)]
        answer, plain = answers["guide/fr/keep.md"], answers["guide/fr/delete.md"]
        built = replace(seen, id="evidence:built", snapshot=pages_[0], excerpt="", observed=None, dependencies={"file:source:policy support.md": "0" * 64})
        item = next(f for f in findings if answer.id in f.decisions)
        last = next(f for f in findings if answer.id not in f.decisions)
        before = reported.reconcile(self, self.config)
        self.assertEqual({f.rests_on for f in before.findings if f.owner == "translation"}, {("guide",)})
        save(seen, built, replace(plain, evidence=(built.ref,)), replace(answer, evidence=(seen.ref,), reason="Version 1 keeps them for 43 days."), replace(last, extra={**last.extra, "product": [seen.ref]}),
             r.Packet(id="packet:one", rev=1, project=answer.project, run=run, ordinal=1, reason="Kept for 43 days", items=(places["guide/ar/delete.md"].id, seen.ref)))
        save(replace(item, decisions=(*item.decisions, other.id)))
        save(answer, item)
        report = self.checked("product-1")
        self.assertEqual(self.rests(report, "guide/fr/keep.md", "translation"), {"guide", "product-1"})
        self.assertEqual(self.rests(report, "guide/fr/delete.md", "translation"), {"guide", "policy"}, "the policy was read to find it")
        rests = {f.id: f.rests_on for f in report.findings}
        self.assertLessEqual({"guide-1", "product-1"}, set(rests[item.id]))
        self.assertIn("product-1", rests[last.id])
        self.assertEqual([o.rests_on for o in report.open if o.kind == "recheck"], [("guide", "product-1")])

    def test_a_comparison_that_is_no_longer_configured(self):
        """Nobody knows any more which pages it read, so it could be each of them."""
        text = self.config.read_text(encoding="utf-8")
        self.config.write_text(text[:text.index("[[translations]]")], encoding="utf-8")
        self.cli("watch", self.config, code=None)
        report = self.checked("guide", "site")
        old = [f for f in report.findings if f.owner == "translation"]
        self.assertTrue(old)
        self.assertEqual({f.rests_on for f in old}, {tuple(sorted(s.name for s in report.sources))})

    def test_places_lie_in_the_scope_of_their_source(self):
        report = self.checked()
        told = {p.spot.source: p.scope.dims.get("version") for p in report.places if p.kind == "statement"}
        self.assertEqual({told["guide"], told["site"]}, {("2",)})
        self.assertEqual(told["guide-1"], ("1",))


class ReadingTests(Cases):
    def test_a_damaged_report_is_refused(self):
        report = self.changed()
        good = view.to_wire(report)
        self.assertEqual(view.from_wire(copy.deepcopy(good)), report)

        def damaged(change: Callable[[dict], Any]) -> str:
            data = copy.deepcopy(good)
            change(data)
            with self.assertRaises(KazProofError) as caught:
                view.from_wire(data)
            return str(caught.exception)
        shared = next(i for i, f in enumerate(good["findings"]) if len(f["answers"]) == 1)
        for change, told in ((lambda d: d["totals"][0].update(total=99), "totals do not match"), (lambda d: d["totals"].pop(), "totals do not match"), (lambda d: d["findings"].pop(), "totals do not match"),
                             (lambda d: d["open"].append(d["open"][0]) if d["open"] else d["totals"].clear(), "totals do not match"),
                             (lambda d: d["findings"][0].update(severity="Low"), "totals do not match"), (lambda d: d["findings"][0].update(status="withdrawn"), "totals do not match"),
                             (lambda d: d["findings"].append(d["findings"][0]), "contains an ID twice"), (lambda d: d["proofs"].clear(), "which is not in proofs"),
                             (lambda d: d["findings"][shared].update(places=[]), "other places than its answers"), (lambda d: d["findings"][0].update(answers=["decision:none"]), "which is not in answers"),
                             (lambda d: d["places"][0]["spot"].update(source="elsewhere"), "which is not in sources"),
                             (lambda d: d.update(schema=2), "schema 2 is not supported"), (lambda d: d.update(format="other"), "no report of KazProof"),
                             (lambda d: d.update(more=1), "more"), (lambda d: d["findings"][0].pop("owner"), "owner"), (lambda d: d["findings"][0].update(owner="nobody"), "owner")):
            self.assertIn(told, damaged(change))
        text = view.dumps(report)
        for cut in (0, len(text) // 2, len(text) - 3):
            with self.assertRaises((KazProofError, ValueError)):
                view.read(text[:cut])
        with self.assertRaises(UnsupportedSchema):
            view.read("[]")


class SelectionTests(Cases):
    def test_places_narrow_everything_and_findings_only_themselves(self):
        whole = self.changed()
        arabic = select(whole, {"language": ["ar"]})
        self.assertEqual({p.language for p in arabic.places}, {"ar"})
        self.assertTrue(arabic.findings)
        self.assertLessEqual({f.id for f in arabic.findings}, {f.id for f in whole.findings})
        for item in arabic.findings:
            full = next(f for f in whole.findings if f.id == item.id)
            self.assertEqual(item.places, tuple(i for i in full.places if i in {p.id for p in arabic.places}), "the other places of a shared finding are gone")
        self.assertEqual(arabic.left_out["places"], len(whole.places) - len(arabic.places))
        docs = select(whole, {"owner": ["product"]})
        self.assertEqual((docs.count("places"), docs.count("answers")), (whole.count("places"), whole.count("answers")))
        self.assertEqual(docs.total("findings", "owner").counts.keys(), {"product"})
        self.assertEqual(docs.selection, {"owner": ("product",)})

    def mixed(self, report: view.Report) -> view.Report:
        """More than a small example has: a finding with two questions, differences at each place, and open rows of all kinds."""
        held, places = {a.id: a for a in report.answers}, {p.id: p for p in report.places}
        first = next(f for f in report.findings if f.outstanding and len(f.answers) == 1)
        others = {places[a.place].language: a for a in report.answers if a.current and a.question == "publication" and places[a.place].language != places[first.places[0]].language}
        members = [held[first.answers[0]], *others.values()]
        self.assertEqual(len(members), 3)
        joined = replace(first, answers=tuple(a.id for a in members), places=tuple(a.place for a in members), questions=tuple(sorted({a.question for a in members})),
                         differences=tuple(view.Difference(place=a.place, kind="value", severity="High", told=a.id) for a in members))
        opened = [view.Open(kind="undocumented", id=f"{s.name} {q}", spot=view.Spot(source=s.name, path="x"), text="x", reason="x", question=q) for s in report.sources for q in (None, "behavior", "translation")]
        opened += [view.Open(kind="insufficient", id=f"open {a}", spot=places[held[a].place].spot, text="x", reason="x", place=held[a].place, answer=a, question=held[a].question) for a in joined.answers]
        return view.verify(view.counted(replace(report, findings=tuple(joined if f.id == joined.id else f for f in report.findings), open=(*report.open, *opened))))

    def test_every_choice_keeps_exactly_what_fits(self):
        """Compare with a plain filter over the rows of the whole report."""
        whole, rng = self.mixed(self.changed()), random.Random(7)
        held = {p.id: p for p in whole.places}
        choices = {"severity": r.SEVERITIES, "owner": r.OWNERS, "status": r.STATUSES, "since": view.SINCE, "question": r.QUESTIONS, "source": [s.name for s in whole.sources], "language": sorted({p.language for p in whole.places})}
        found = 0
        for _ in range(150):
            wanted = {k: rng.sample(list(v), rng.randint(1, min(3, len(v)))) for k, v in choices.items() if rng.random() < 0.35}
            part = select(whole, wanted)
            fits = lambda name, value: name not in wanted or value in wanted[name]  # noqa: E731
            places = {p.id for p in whole.places if fits("source", p.spot.source) and fits("language", p.language)}
            answers = {a.id for a in whole.answers if a.place in places and fits("question", a.question)}
            findings = {f.id: [held[a.place].id for a in whole.answers if a.id in f.answers and a.id in answers] for f in whole.findings
                        if set(f.answers) & answers and fits("severity", f.severity) and fits("owner", f.owner) and fits("status", f.status) and fits("since", f.since)}
            self.assertEqual({f.id: sorted(f.places) for f in part.findings}, {k: sorted(set(v)) for k, v in findings.items()}, wanted)
            self.assertEqual({a.id for a in part.answers if a.current}, {a.id for a in whole.answers if a.current and a.id in answers}, wanted)
            self.assertEqual(view.problems(part), [])
            answers = {a.id: a for a in part.answers}
            for item in part.findings:
                self.assertEqual((item.questions, {d.place for d in item.differences} - {*item.places}), (tuple(sorted({answers[a].question for a in item.answers})), set()))
            self.assertEqual({p.id for p in part.proofs}, {e for a in part.answers for e in a.evidence})
            self.assertEqual({a.id for a in part.answers if not a.current}, {a for f in part.findings for a in f.answers if not answers[a].current})
            self.assertEqual({o.id for o in part.open}, {o.id for o in whole.open if fits("source", o.spot.source) and (o.question is None or fits("question", o.question)) and (o.place is None or o.place in places) and (o.answer is None or answers.get(o.answer))}, wanted)
            found += bool(findings) and bool(wanted)
        self.assertGreater(found, 20, "the choices are not all empty")

    def test_a_choice_that_cannot_be_met_is_refused(self):
        whole = self.view()
        for wanted, told in (({"source": ["nowhere"]}, "no source nowhere"), ({"language": ["de"]}, "no language de"), ({"color": ["red"]}, "narrowed by color")):
            with self.assertRaisesRegex(InvalidInput, told):
                select(whole, wanted)
        self.cli("report", self.config, "--compared-with", "none", "--since", "new", code=2)
        self.assertIn("no earlier state", self.stderr)
        self.assertEqual(select(whole, {"owner": []}), whole)


class PlaceTests(unittest.TestCase):
    def test_a_place_is_said_in_words_and_the_exact_one_can_be_looked_up(self):
        spot = view.Spot(source="help", path="seats.docx", pointer="word/document.xml /body/p[2]")
        for language, words in (("en", "paragraph 2"), ("ar", "الفقرة 2")):
            writer = compose.Composer.__new__(compose.Composer)  # Only its words, without a report.
            writer.language, writer.comma = language, ", "
            self.assertEqual(writer.spot(spot), (Code("help/seats.docx"), ", ", words))
            self.assertIn(Code("word/document.xml /body/p[2]"), writer.spot(spot, exact=True))
            self.assertEqual(writer.spot(replace(spot, pointer="some/other.part")), (Code("help/seats.docx some/other.part"),))


class MachineTests(Cases):
    def tables(self, *args: str) -> dict[str, list[dict[str, str]]]:
        self.cli("report", self.config, "--format", "csv", *args)
        return {name.removesuffix(".csv"): list(csv.DictReader(io.StringIO(data.decode("utf-8-sig")))) for name, data in self.files().items() if name.endswith(".csv")}

    def test_all_formats_count_the_same(self):
        self.changed()
        for args in ((), ("--language", "ar"), ("--owner", "product", "--severity", "High"), ("--source", "site")):
            with self.subTest(args):
                report = self.view(*args)
                self.cli("report", self.config, "--format", "json", "--format", "jsonl", "--format", "csv", *args)
                files = self.files()
                self.assertEqual(view.read(files["report.json"].decode()), report)
                rows = [json.loads(x) for x in files["report.jsonl"].decode().splitlines()]
                kinds = Counter(x["row"] for x in rows)
                self.assertEqual(rows[-1], {"row": "end", "format": view.FORMAT, "schema": 1, "rows": len(rows) - 1})
                rebuilt = {k: x for k, x in rows[0].items() if k != "row"} | {t: [{k: x for k, x in row.items() if k != "row"} for row in rows if row["row"] == name] for t, name in machine.ROWS.items()}
                self.assertEqual(view.from_wire(rebuilt), report, "the lines hold the whole view")
                self.assertEqual((kinds["finding"], kinds["place"]), (len(report.findings), len(report.places)))
                sheets = self.tables(*args)
                self.assertEqual(len({x["finding"] for x in sheets["findings"]}), report.count("findings"))
                closed = {f.id for f in report.findings if not f.outstanding}
                self.assertEqual(Counter(x["owner"] for x in sheets["findings"] if x["finding"] not in closed), Counter(report.total("affected", "owner").counts))
                self.assertEqual(len({x["place"] for x in sheets["statements"]}), report.count("places"))
                self.assertEqual(Counter(x["verdict"] for x in sheets["statements"] if x["answer"]), Counter(report.total("answers", "verdict").counts))
                self.assertEqual(Counter(x["kind"] for x in sheets["open"]), Counter(report.total("open", "kind").counts))
                self.assertEqual(sum(int(x["count"]) for x in sheets["totals"] if (x["table"], x["by"]) == ("findings", "status")), report.count("findings"))

    def test_a_line_is_a_line_for_everybody(self):
        report = replace(self.view(), project="a\u2028b\u2029c\u0085d\re")
        lines = "".join(machine.json_lines(report)).splitlines()
        self.assertEqual((json.loads(lines[0])["project"], len(lines)), (report.project, json.loads(lines[-1])["rows"] + 1))

    def test_cells_are_never_run(self):
        """Values that spreadsheet programs would treat as a formula or a command."""
        for text in ("=1+1", "+1", "-1", "@SUM(A1)", "\t=1", "\r=1", "\n=1", "  =1", "'=1", "''=1", "＝1", "－2", "＠x", "＋3", "=HYPERLINK(\"https://example.invalid\",\"x\")", "\u202e=1", "\ufeff=1"):
            cell = machine.guarded(text)
            with self.subTest(text):
                self.assertTrue(cell.startswith("'") or cell.startswith("["), cell)
                if "[U+" not in cell:
                    self.assertEqual(machine.plain_cell(cell), text)
        for text in ("30 days", "a=b", "'quoted'", "2027-01-01", "", "الحذف", "'"):
            self.assertEqual((machine.guarded(text), machine.plain_cell(machine.guarded(text))), (text, text))
        self.assertEqual((machine.guarded(-3), machine.guarded(None)), (-3, ""))
        self.assertEqual(machine.visible("a\u202eb\x00c\u200fd"), "a[U+202E]b[U+0000]c\u200fd", "marks that Arabic needs stay")

    def test_a_statement_that_looks_like_a_formula(self):
        for path in (self.root / "guide" / "en").glob("*.md"):
            path.write_text(path.read_text(encoding="utf-8") + "\n=cmd|' /C calc'!A0 must stay 30 days.\n", encoding="utf-8")
        self.cli("snapshot", self.config, code=None)
        self.cli("extract", self.config, code=None)
        self.cli("watch", self.config, code=None)
        sheets = self.tables()
        texts = [x["statement"] for x in sheets["statements"] if "calc" in x["statement"]]
        self.assertTrue(texts)
        for sheet in self.files().items():
            if sheet[0].endswith(".csv"):
                for row in csv.reader(io.StringIO(sheet[1].decode("utf-8-sig"))):
                    self.assertFalse([c for c in row if c.lstrip().startswith(("=", "+", "@"))], sheet[0])

    def test_arabic_survives(self):
        data = (self.tables(), self.files()["statements.csv"])[1]
        self.assertTrue(data.startswith(b"\xef\xbb\xbf"))
        self.assertIn("تُحفظ السجلات".encode(), data)


class FolderTests(ProjectCase):
    FORM = "test.files"

    def put(self, files: dict[str, bytes], **about: Any) -> dict[str, Any]:
        return folder.replace_all(self.base / "out", self.FORM, files, about)

    def names(self) -> set[str]:
        return {p.name for p in (self.base / "out").iterdir()}

    def test_files_are_replaced_and_old_ones_go(self):
        listed = self.put({"a.txt": b"1", "b.txt": b"2"}, level="brief")
        self.assertEqual((listed["level"], listed["files"]["a.txt"]), ("brief", {"bytes": 1, "sha256": hashlib.sha256(b"1").hexdigest()}))
        self.assertEqual(json.loads((self.base / "out" / "manifest.json").read_bytes()), listed)
        self.put({"a.txt": b"3"})
        self.assertEqual(self.names(), {"a.txt", "manifest.json"})
        self.put({"a.txt": b"3"})

    def test_files_of_others_stay(self):
        self.write("out/notes.txt", "mine")
        self.put({"a.txt": b"1"})
        self.assertEqual(self.names(), {"notes.txt", "a.txt", "manifest.json"})
        with self.assertRaisesRegex(KazProofError, "notes.txt"):
            self.put({"notes.txt": b"2"})
        self.write("out/a.txt", "edited by hand")
        for files in ({"a.txt": b"2"}, {"b.txt": b"2"}):  # Neither replaced nor removed.
            with self.assertRaisesRegex(KazProofError, "a.txt in the output folder was changed"):
                self.put(files)
            self.assertEqual((self.base / "out" / "a.txt").read_text(), "edited by hand")
        for other in ({"name": "web app"}, {"format": "other.files", "schema": 1, "files": {}}, []):
            self.write("out/manifest.json", json.dumps(other))
            with self.assertRaisesRegex(KazProofError, "was not written by this command"):
                self.put({"c.txt": b"2"})
        self.assertNotIn("c.txt", self.names())

    def test_a_folder_in_the_place_of_a_file(self):
        self.write("out/a.txt/inside.txt", "mine")
        with self.assertRaisesRegex(KazProofError, "a.txt"):
            self.put({"a.txt": b"1"})

    def test_a_link_is_never_followed(self):
        """The file behind it holds what was listed, and still it is not the file that was written."""
        self.put({"a.txt": b"1"})
        other = self.write("other.txt", "1")
        (self.base / "out" / "a.txt").unlink()
        try:
            (self.base / "out" / "a.txt").symlink_to(other)
        except OSError:
            self.skipTest("this computer does not allow links")
        with self.assertRaisesRegex(KazProofError, "a.txt"):
            self.put({"a.txt": b"2"})
        self.assertEqual(other.read_bytes(), b"1")

    def test_names_cannot_leave_the_folder(self):
        for name in ("../a.txt", "a/b.txt", "C:a", "", ".hidden", "manifest.json", "A.txt", "con:"):
            with self.assertRaises(KazProofError):
                self.put({name: b"1"})
        self.assertFalse((self.base / "a.txt").exists())

    def test_a_forged_list_removes_nothing_outside(self):
        self.write("keep.txt", "mine")
        self.write("out/manifest.json", json.dumps({"format": self.FORM, "files": {"../keep.txt": {"sha256": hashlib.sha256(b"mine").hexdigest()}}}))
        with self.assertRaises(KazProofError):
            self.put({"a.txt": b"1"})
        self.assertTrue((self.base / "keep.txt").exists())

    def test_an_interruption_can_be_repeated_at_every_point(self):
        old, new = {"a.txt": b"1", "b.txt": b"1", "c.txt": b"1"}, {"a.txt": b"2", "b.txt": b"2", "d.txt": b"2"}
        real, reached = folder.write_atomic, 0
        for stop in range(1, 10):
            shutil.rmtree(self.base / "out", ignore_errors=True)
            self.put(old)
            left = [stop]

            def write(path: Path, data: bytes) -> None:
                left[0] -= 1
                if not left[0]:
                    raise KeyboardInterrupt
                real(path, data)
            try:
                with patch.object(folder, "write_atomic", write):
                    self.put(new)
            except KeyboardInterrupt:
                reached += 1
                listed = json.loads((self.base / "out" / "manifest.json").read_bytes())["files"]
                self.assertEqual(listed.keys(), old.keys(), "the list never names a mixture as finished")
                self.assertEqual("manifest.next.json" in self.names(), stop > 1)
            self.put(new)
            self.assertEqual(self.names(), {*new, "manifest.json"}, stop)
            self.assertEqual({n: (self.base / "out" / n).read_bytes() for n in new}, new)
        self.assertEqual(reached, 4)


class TargetTests(Cases):
    def test_reports_never_land_in_what_is_read(self):
        for where in ("guide", "guide/en", ".", ".kazproof", ".kazproof/reports"):
            with self.subTest(where):
                self.cli("report", self.config, "--format", "json", "--output", self.root / where, code=2)
                self.assertIn("overlaps with", self.stderr)
        self.cli("report", self.config, "--format", "json", "--output", self.config, code=2)
        self.assertIn("is a file", self.stderr)
        self.cli("report", self.config, "--output", self.base / "elsewhere")
        self.assertEqual({p.name for p in (self.base / "elsewhere").iterdir()}, {"brief.en.html", "report.en.html", "manifest.json"})

    def test_the_list_tells_what_the_files_show(self):
        self.changed()
        self.cli("report", self.config, "--format", "json", "--language", "ar")
        listed, files = json.loads(self.files()["manifest.json"]), self.files()
        self.assertEqual((listed["format"], listed["selection"], listed["project"], listed["baseline"]), ("kazproof.report-files", {"language": ["ar"]}, load_project(self.config).project, None))
        self.assertEqual({n: hashlib.sha256(files[n]).hexdigest() for n in listed["files"]}, {n: x["sha256"] for n, x in listed["files"].items()})
        self.assertNotIn(str(self.base).encode(), b"".join(files.values()), "no path of this computer")


if __name__ == "__main__":
    unittest.main()
