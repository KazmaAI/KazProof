"""Audit import: identity, history, reconciliation, resume and round trips."""
from __future__ import annotations

import json
from pathlib import Path
import shutil
import sys
import unittest
from unittest.mock import patch
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests")]

from kazproof.app import importing
from kazproof.domain.records import make_id
from kazproof.project import load_project
from kazproof.report.arabic import sentence
from kazproof.storage.store import Store
from support import archive
from support.project import ProjectCase, source_toml


def ident(kind, *parts):
    return make_id(kind, "sample-audit", *parts)


class ImportCase(ProjectCase):
    def setUp(self):
        super().setUp()
        self.write("help/guide.md", "# Guide\nRetention is 14 days.\nRun the export command.\n")
        self.write("product/settings.toml", "[retention]\ndays = 14\n")
        self.configure(source_toml("help"), source_toml("product", role="behavior"))
        self.cli("init", self.config)
        self.folder = archive.write_folder(self.base / "audit", archive.build())

    def store(self) -> Store:
        store = Store.open(load_project(self.config).state, readonly=True)
        self.addCleanup(store.close)
        return store

    def rewrite(self, name: str, change, *, pin: bool = True) -> None:
        """Change one member and, unless told otherwise, its declared digest."""
        files = {k: v for k, v in archive.build().items() if k != "archive.json"}
        files[name] = change(files[name])
        shutil.rmtree(self.folder)
        content = archive.build(files)
        if not pin:
            content["archive.json"] = archive.build()["archive.json"]
        archive.write_folder(self.folder, content)

    def untouched(self) -> None:
        kinds = self.result("workspace", "check", self.config)["records"]
        self.assertEqual(kinds, {})


class ReconciliationTests(ImportCase):
    def test_totals_ids_and_history(self):
        report = self.result("import", self.config, self.folder)
        self.assertTrue(report["activated"])
        self.assertEqual(report["unique"], {"claims": 6, "findings": 4, "withdrawn": 1, "documents": 3, "groups": 2})
        latest = report["passes"][1]
        self.assertEqual(latest["verdicts"], {"TRUE": 2, "FALSE": 2, "UNVERIFIED": 1})
        self.assertEqual(latest["severity"], {"Critical": 1, "Medium": 1})
        self.assertEqual(latest["owner"], {"docs": 1, "policy": 1})
        self.assertEqual(report["not_repeated"], {"pass-2": ["C-4"]})
        self.assertEqual(report["repeated_text"], 1)
        store = self.store()
        self.assertFalse(store.problems())
        history = store.history(ident("claim", "C-1"))
        self.assertEqual([(c.text, c.origin.run) for c in history],
                         [("Retention is 30 days.", "pass-1"), ("Retention is 14 days.", "pass-2")])
        self.assertEqual({c.origin.id for c in store.heads("claim")}, {f"C-{n}" for n in range(1, 7)})
        self.assertEqual(store.get(ident("claim", "C-3")).extra["reviewer_note"], "checked twice")

    def test_verdicts_stay_attributed_and_uninferred(self):
        self.cli("import", self.config, self.folder)
        store = self.store()
        decisions = store.history(ident("decision", "C-1", 0))
        self.assertEqual([(d.verdict, d.basis) for d in decisions], [("contradicted", "imported"), ("supported", "imported")])
        self.assertEqual(decisions[1].supersedes, decisions[0].ref)
        self.assertEqual(decisions[0].extra["verdict"], "FALSE")
        self.assertEqual(store.get(ident("decision", "C-6", 0)).verdict, "insufficient")
        self.assertEqual(store.get(ident("decision", "C-4", 0)).origin.run, "pass-1", "a pass that skipped it adds nothing")

    def test_findings_withdrawals_and_groups(self):
        self.cli("import", self.config, self.folder)
        store = self.store()
        self.assertEqual([f.status for f in store.history(ident("finding", "F-5"))], ["open", "withdrawn"])
        self.assertIn("outside the stated scope", store.get(ident("finding", "F-5")).reason)
        resolved = store.get(ident("finding", "F-1"))
        self.assertEqual(resolved.status, "closed")
        self.assertIn("pass-2", resolved.reason)
        self.assertEqual(store.get(ident("finding", "F-2")).severity, "Critical")
        self.assertEqual(store.get(ident("finding", "F-6")).owner, "policy")
        self.assertEqual(store.get(ident("cause", "G-2")).members, (ident("finding", "F-5"), ident("finding", "F-6")))

    def test_every_location_and_coverage_limit_is_kept(self):
        self.cli("import", self.config, self.folder)
        store = self.store()
        lines = [store.get(ident("occurrence", "C-2", n)).locator.start_line for n in (0, 1)]
        self.assertEqual(lines, [2, 9])
        coverage = {c.path: c for c in store.heads("coverage")}
        self.assertEqual(coverage["archive.md"].status, "partial")
        self.assertTrue(coverage["guide.ar.md"].sample)
        self.assertEqual(coverage["guide.md"].completed, ("1-6",))
        selector = next(s for s in store.heads("selector") if s.path == "settings.toml")
        self.assertEqual((selector.source, selector.lines), ("source:product", (2, 2)))

    def test_raw_rows_are_reachable_byte_for_byte(self):
        self.cli("import", self.config, self.folder)
        store = self.store()
        origin = store.get(ident("claim", "C-2")).origin
        row = store.blobs.get(origin.raw).splitlines()[origin.row - 1]
        self.assertEqual(row, (self.folder / "pass-2/claims.jsonl").read_bytes().splitlines()[1])

    def test_dry_run_writes_nothing(self):
        report = self.result("import", self.config, self.folder, "--dry-run")
        self.assertFalse(report["activated"])
        self.assertEqual(report["unique"]["claims"], 6)
        self.untouched()

    def test_flat_ledger_needs_explicit_mapping_or_keeps_virtual_sources(self):
        report = self.result("import", self.config, ROOT / "examples/retention", "--map", "documents=help", "--map", "evidence=product")
        self.assertEqual(report["unique"]["claims"], 5)
        self.assertEqual(report["unique"]["withdrawn"], 1)
        store = self.store()
        self.assertEqual({o.source for o in store.heads("occurrence")}, {"source:help"})
        translated = [o for o in store.heads("occurrence") if o.translation_of]
        self.assertEqual(len(translated), 1)
        note, = report["notes"]  # A person reads this, so it says what it means for her and nothing about the kind of file.
        self.assertIn("does not say when it was made", note)
        self.assertNotRegex(note, "ledger|pass|declared")
        self.assertTrue(sentence(note), "in Arabic as well")
        self.cli("import", self.config, ROOT / "examples/retention", "--map", "documents=absent", code=2)

    def test_a_statement_without_a_line(self):
        """Many audits name no line, and nobody makes one up for them: not the import, not the check and not the list."""
        claims = [archive.claim("C-1", "guide.md", 2, archive.RETENTION_EN, "FALSE", []), archive.claim("C-2", "guide.ar.md", 2, "تُحفظ الملفات سنة كاملة.", "FALSE", [], "ar")]
        claims = [{k: v for k, v in x.items() if k != "line"} for x in claims]
        self.write("help/guide.md", f"# Guide\n{archive.RETENTION_EN}\n")
        self.write("help/guide.ar.md", "# دليل\nنرحب بكم كل يوم.\n")
        findings = [dict(id=f"F-{n}", claim_id=f"C-{n}", severity="High", topic="Retention", actual="Rule 2 says 14 days") for n in (1, 2)]
        for line in ({}, {"line": None}):
            name = f"plain{len(line)}"
            folder = archive.write_folder(self.base / name, {"claims.jsonl": archive.jsonl([{**x, **line} for x in claims]), "findings.jsonl": archive.jsonl(findings)})
            self.result("import", self.config, folder, "--map", "documents=help", "--name", name)
            self.cli("audit", self.config, code=None)
            store = self.store()
            taken = [o for o in store.heads("occurrence") if o.origin and o.origin.namespace == name]
            self.assertEqual({o.locator.start_line for o in store.history(taken[0].id)[:1] + store.history(taken[1].id)[:1]}, {None})
            found = {x["number"]: x["places"][0] for x in self.result("review", "earlier", self.config, "--audit", name, code=None)["findings"]}
            self.assertEqual({k: (x["became"], x["place"]) for k, x in found.items()}, {"F-1": ("stands", "help/guide.md:2"), "F-2": ("changed", "help/guide.ar.md")})
            self.assertEqual((found["F-2"]["today"]["text"], found["F-2"]["today"]["line"]), ("", None))
        for bad in (0, -1, "two", 2.5, True):
            folder = archive.write_folder(self.base / "bad", {"claims.jsonl": archive.jsonl([{**claims[0], "line": bad}]), "findings.jsonl": archive.jsonl(findings[:1])})
            self.cli("import", self.config, folder, "--map", "documents=help", "--name", "bad", code=2)
            self.assertIn("needs positive line numbers", self.stderr)

    def test_a_table_or_a_report_gets_a_way_on(self):
        """Nothing is guessed from the columns of a table. The message names the forms, what to write and an example."""
        folder = archive.write_folder(self.base / "sheet", {"findings.csv": "Finding;Page;Text\nD-1;guide.md;Retention is 30 days.\n".encode()})
        for source in (folder, folder / "findings.csv", self.write("report.md", "# Findings\n")):
            with self.subTest(source.name):
                self.cli("import", self.config, source, code=2)
                for part in ("archive.json, claims.jsonl or export.json", "CSV or Excel", "claims.jsonl with findings.jsonl beside it", "docs/FORMATS.md", "examples/old-findings"):
                    self.assertIn(part, self.stderr)
        told = str(sentence(self.stderr.strip().removeprefix("kazproof: ")))
        self.assertTrue(all(x in told for x in ("claims.jsonl", "CSV", "docs/FORMATS.md", "examples/old-findings")), told)
        folder = archive.write_folder(self.base / "half", {"claims.jsonl": archive.jsonl([archive.claim("C-1", "guide.md", 2, "x", "TRUE", [])])})
        self.cli("import", self.config, folder, code=2)
        self.assertIn("missing archive member findings.jsonl", self.stderr)
        for name, text in (("archive.json", b"{broken"), ("archive.json", b"{}")):  # A damaged archive is still called damaged.
            self.cli("import", self.config, archive.write_folder(self.base / "damaged", {name: text, "claims.jsonl": b""}), code=2)
            self.assertIn("archive.json", self.stderr)
            self.assertNotIn("simple form", self.stderr)

    def test_the_example_for_old_audits(self):
        """The folder that the message names fits the pages of another example, as the guide says."""
        shutil.copytree(ROOT / "examples/policy-change", self.base / "shop")
        config = self.base / "shop/project.toml"
        self.cli("init", config)
        self.cli("snapshot", config, code=None)
        words = (ROOT / "examples/old-findings", "--map", "help/=help", "--map", "training/=training", "--map", "policy/=policy")
        fit = self.result("import", config, *words, "--dry-run")["fit"]
        self.assertEqual((fit["found"]["found"], fit["found"]["changed"], fit["found"]["unmapped"], fit["evidence"]["found"], fit["proposal"]), (4, 1, 0, 4, None))
        self.cli("import", config, *words)
        found = self.result("review", "earlier", config, code=None)["findings"]
        self.assertEqual([(x["number"], x["status"], x["became"]) for x in found], [("OLD-1", "open", "stands"), ("OLD-2", "withdrawn", "stands"), ("OLD-3", "open", "changed"), ("OLD-4", "open", "stands")])

    def test_notes_have_arabic_words(self):
        told = sentence("pass-2 lists F-4 in the groups R-1 and R-2. It is kept in R-1.")
        self.assertTrue(told)
        self.assertEqual([x in str(told) for x in ("pass-2", "F-4", "R-1", "R-2")], [True] * 4)


class RejectionTests(ImportCase):
    def reject(self, message: str, code: int = 2) -> None:
        self.cli("import", self.config, self.folder, code=code)
        self.assertIn(message, self.stderr)
        self.untouched()

    def test_targeted_diagnostics(self):
        name = "pass-2/claims.jsonl"
        cases = [
            ("digest", name, lambda b: b + b"\n", False, "does not match its declared digest"),
            ("broken row", name, lambda b: b.replace(b'{"claim"', b'{"claim', 1), True, "pass-2/claims.jsonl:1"),
            ("duplicate id", name, lambda b: b + b.splitlines(True)[0], True, "C-1"),
            ("no verdict", name, lambda b: b.replace(b'"verdict": "UNVERIFIED"', b'"verdict": ""'), True, "pass-2/claims.jsonl:5"),
            ("new verdict", name, lambda b: b.replace(b"UNVERIFIED", b"MAYBE"), True, "MAYBE"),
            ("bad line", name, lambda b: b.replace(b'"line": 5', b'"line": 0'), True, "line"),
            ("bad path", name, lambda b: b.replace(b'"doc": "guide.ar.md"', b'"doc": "../x"'), True, "pass-2/claims.jsonl:2"),
            ("bad citation", name, lambda b: b.replace(b"commands.txt:1", b"commands.txt:x"), True, "evidence"),
            ("orphan finding", "pass-2/findings.csv", lambda b: b.replace(b"C-6", b"C-9"), True, "C-9"),
            ("orphan withdrawal", "pass-2/withdrawn.jsonl", lambda b: b.replace(b"F-5", b"F-9"), True, "F-9"),
            ("orphan group", "pass-2/groups.jsonl", lambda b: b.replace(b'"F-2"', b'"F-8"'), True, "F-8"),
            ("missing coverage", "pass-2/coverage.csv", lambda b: b.replace(b"guide.ar.md,ar", b"other.md,ar"), True, "guide.ar.md"),
            ("count", "pass-2/claims.jsonl", lambda b: b"".join(b.splitlines(True)[:4]), True, "C-6"),
        ]
        for label, member, change, pin, message in cases:
            with self.subTest(label=label):
                self.rewrite(member, change, pin=pin)
                self.reject(message)

    def test_wrong_types_never_look_like_a_defect(self):
        """Every field of every JSON row takes every wrong type. The reader names the place or accepts the value."""
        from kazproof.domain.errors import KazProofError
        from kazproof.sources import audit
        from kazproof.sources.archive import Archive
        original = {k: v for k, v in archive.build().items() if k != "archive.json"}
        tried = 0
        for member in (n for n in original if n.endswith(".jsonl")):
            rows = [json.loads(x) for x in original[member].splitlines()]
            for name in sorted({k for row in rows for k in row} | {"english_claim_id", "repo_claim_id", "inherited_from"}):
                for value in ([], ["x"], {}, {"a": 1}, 7, True, None, "", "\u0000", "1" * 5000):
                    changed = archive.jsonl([{**rows[0], name: value}, *rows[1:]])
                    path = archive.write_zip(self.base / "typed.zip", archive.build({**original, member: changed}))
                    with self.subTest(member=member, name=name, value=value), Archive(path) as source:
                        try:
                            audit.read_archive(source)
                        except KazProofError as error:
                            self.assertRegex(str(error), r"pass-\d")
                    tried += 1
        self.assertGreater(tried, 200)

    def test_declared_totals_must_reconcile(self):
        content = archive.build()
        meta = json.loads(content["archive.json"])
        meta["passes"][1]["declared"]["severity"] = {"Critical": 2}
        content["archive.json"] = json.dumps(meta).encode()
        archive.write_folder(self.folder, content)
        self.reject("severity")

    def test_unsafe_and_unsupported_archives(self):
        content = archive.build()
        for label, change, message in [
            ("schema", {"schema": 2}, "schema"), ("format", {"format": "other"}, "format"),
            ("extra key", {"surprise": 1}, "surprise"), ("predecessor", None, "predecessor")]:
            meta = json.loads(content["archive.json"])
            if change:
                meta.update(change)
            else:
                meta["passes"][1]["predecessor"] = "pass-0"
            archive.write_folder(self.folder, {**content, "archive.json": json.dumps(meta).encode()})
            with self.subTest(label=label):
                self.reject(message)
        (self.folder / "archive.json").unlink()
        self.reject("archive.json")

    def test_a_damaged_file_is_told_wherever_the_damage_is(self):
        """Every third byte takes another value, one at a time. Nothing but a clear refusal or the exact content may come out."""
        from kazproof.domain.errors import InvalidInput
        from kazproof.sources.archive import Archive
        content = {k: v for k, v in archive.build().items() if k in ("archive.json", "pass-1/claims.jsonl")}
        whole = archive.write_zip(self.base / "whole.zip", content).read_bytes()
        path, told = self.base / "damaged.zip", 0
        for at in range(0, len(whole), 3):
            path.write_bytes(whole[:at] + bytes([whole[at] ^ 0x95]) + whole[at + 1:])
            with self.subTest(at=at):
                try:
                    with Archive(path) as source:
                        for name, data in content.items():
                            self.assertEqual(source.read(name), data)
                except InvalidInput as error:
                    self.assertNotIn("decompress", str(error))
                    told += 1
        self.assertGreater(told, len(whole) // 6)

    def test_reading_reserves_only_the_real_size(self):
        import tracemalloc
        from kazproof.sources.archive import Archive
        tracemalloc.start()
        self.addCleanup(tracemalloc.stop)
        with Archive(self.folder) as source:
            source.read("pass-1/claims.jsonl")
        self.assertLess(tracemalloc.get_traced_memory()[1], 1_000_000)

    def test_zip_is_read_without_extraction(self):
        path = archive.write_zip(self.base / "audit.zip", archive.build())
        self.assertTrue(self.result("import", self.config, path)["activated"])
        self.assertFalse((self.base / "pass-1").exists())

    def test_hostile_zip_members(self):
        for label, name in [("traversal", "../evil.jsonl"), ("absolute", "/evil"), ("drive", "C:/evil"), ("twice", "archive.json")]:
            path = archive.write_zip(self.base / f"{label}.zip", archive.build())
            with zipfile.ZipFile(path, "a") as handle:
                import warnings
                with warnings.catch_warnings():
                    warnings.simplefilter("ignore")
                    handle.writestr(name, b"x")
            with self.subTest(label=label):
                self.cli("import", self.config, path, code=2)
                self.assertIn("archive", self.stderr)
        bomb = self.base / "bomb.zip"
        with zipfile.ZipFile(bomb, "w", zipfile.ZIP_DEFLATED) as handle:
            handle.writestr("archive.json", b" " * 60_000_000)
        self.cli("import", self.config, bomb, code=2)
        self.assertIn("compress", self.stderr)
        self.untouched()


class ResumeTests(ImportCase):
    def test_interrupted_staging_resumes_and_stays_invisible(self):
        calls = []

        def stop():
            calls.append(1)
            return len(calls) == 3
        with patch.object(importing, "BATCH", 5):
            with patch.object(importing, "cancelled", stop):
                self.cli("import", self.config, self.folder, code=130)
            self.untouched()
            interrupted = self.store().runs("import")[0]
            self.assertEqual((interrupted.status, interrupted.cursor), ("running", 10))
            report = self.result("import", self.config, self.folder)
        self.assertTrue(report["activated"])
        done = self.store().runs("import")
        self.assertEqual([(x.id, x.status, x.attempt) for x in done], [(interrupted.id, "completed", 2)])
        self.assertFalse(self.store().problems())

    def test_failure_during_activation_keeps_the_prior_view(self):
        with patch.object(importing, "_activated", side_effect=RuntimeError("power")):
            self.cli("import", self.config, self.folder, code=4)
        self.untouched()
        self.assertTrue(self.result("import", self.config, self.folder)["activated"])

    def test_process_killed_during_activation(self):
        import subprocess
        script = ("import os, sys; sys.path.insert(0, sys.argv[1])\n"
                  "from pathlib import Path\nfrom kazproof.app import importing\n"
                  "importing._activated = lambda: os._exit(9)\n"
                  "importing.run_import(Path(sys.argv[2]), Path(sys.argv[3]))\n")
        done = subprocess.run([sys.executable, "-B", "-c", script, str(ROOT / "src"), str(self.config), str(self.folder)],
                              capture_output=True, timeout=60)
        self.assertEqual(done.returncode, 9, done.stderr)
        self.untouched()
        self.assertEqual(self.store().runs("import")[0].status, "running")
        self.assertTrue(self.result("import", self.config, self.folder)["activated"])
        self.assertFalse(self.store().problems())

    def test_second_worker_cannot_take_a_live_import(self):
        with patch.object(importing, "BATCH", 5), patch.object(importing, "cancelled", side_effect=[False, True]):
            self.cli("import", self.config, self.folder, "--actor", "first", code=130)
        self.cli("import", self.config, self.folder, "--actor", "second", code=2)
        self.assertIn("first", self.stderr)
        self.untouched()

    def test_changed_input_starts_a_linked_run(self):
        with patch.object(importing, "BATCH", 5), patch.object(importing, "cancelled", side_effect=[False, True]):
            self.cli("import", self.config, self.folder, code=130)
        self.rewrite("pass-2/withdrawn.jsonl", lambda b: b.replace(b"tested", b"checked"))
        self.cli("import", self.config, self.folder)
        first, second = self.store().runs("import")
        self.assertEqual((first.status, second.status, second.predecessor), ("abandoned", "completed", first.id))

    def test_repeat_and_extended_import(self):
        content = archive.build()
        meta = json.loads(content["archive.json"])
        only_first = {**meta, "passes": meta["passes"][:1], "files": {k: v for k, v in meta["files"].items() if k.startswith("pass-1")}}
        early = archive.write_folder(self.base / "early", {k: v for k, v in content.items() if k.startswith("pass-1")})
        (early / "archive.json").write_text(json.dumps(only_first), encoding="utf-8")
        self.cli("import", self.config, early)
        self.assertEqual(len(self.store().history(ident("claim", "C-1"))), 1)
        self.cli("import", self.config, self.folder)
        events = self.store().last_event()
        self.assertEqual(len(self.store().history(ident("claim", "C-1"))), 2)
        repeated = self.result("import", self.config, self.folder)
        self.assertTrue(repeated["already_imported"])
        self.assertEqual(self.store().last_event(), events)

    def test_local_review_is_never_overwritten(self):
        content = archive.build()
        self.cli("import", self.config, self.folder)
        from dataclasses import replace
        with Store.open(load_project(self.config).state) as store:
            finding = store.get(ident("finding", "F-2"))
            with store.change("review", actor="reviewer") as change:
                change.save(replace(finding, status="triaged", origin=finding.origin))
        self.rewrite("pass-2/findings.csv", lambda b: b.replace(b"Critical", b"Medium"))
        meta = json.loads((self.folder / "archive.json").read_text("utf8"))
        meta["passes"][1]["declared"].pop("severity", None)
        (self.folder / "archive.json").write_text(json.dumps(meta), encoding="utf8")
        self.cli("import", self.config, self.folder, code=2)
        self.assertIn("F-2", self.stderr)
        self.assertEqual(self.store().get(ident("finding", "F-2")).status, "triaged")


class ExportTests(ImportCase):
    def test_round_trip_into_a_fresh_workspace(self):
        self.cli("import", self.config, self.folder)
        self.cli("snapshot", self.config)
        target = self.base / "portable.zip"
        first = self.result("export", self.config, target)
        self.cli("export", self.config, target, code=2)
        self.cli("export", self.config, self.base / "again.zip")
        self.assertEqual(target.read_bytes(), (self.base / "again.zip").read_bytes(), "exports of one state are identical")
        other = self.base / "other"
        other.mkdir()
        shutil.copyfile(self.config, other / "project.toml")
        self.cli("init", other / "project.toml")
        self.assertTrue(self.result("import", other / "project.toml", target)["activated"])
        store = self.store()
        with Store.open(other / ".kazproof", readonly=True) as copy:
            self.assertFalse(copy.problems())
            for kind in first["records"]:
                left = [store.history(x.id) for x in store.heads(kind)]
                self.assertEqual([copy.history(x.id) for x in copy.heads(kind)], left, kind)
        self.assertTrue(self.result("import", other / "project.toml", target)["already_imported"])

    def test_decisions_and_the_newest_snapshots_survive(self):
        """Several captures, recheck work and a baseline. The copy continues exactly where the original stands."""
        self.cli("import", self.config, self.folder, "--map", "product=product", "--map", "documents=help")
        for days in (14, 15, 16, 17, 18):
            self.write("product/settings.toml", f"[retention]\ndays = {days}\n")
            self.cli("audit", self.config, code=3)
        self.cli("baseline", "freeze", self.config)
        self.cli("export", self.config, self.base / "portable.zip")
        other = self.base / "other"
        other.mkdir()
        shutil.copyfile(self.config, other / "project.toml")
        self.cli("init", other / "project.toml")
        self.cli("import", other / "project.toml", self.base / "portable.zip")
        self.assertFalse(self.store().problems())
        with Store.open(other / ".kazproof", readonly=True) as copy:
            self.assertFalse(copy.problems())
            self.assertGreater(copy.count("packet"), 0)
        for command in (["sources"], ["baseline", "verify"], ["baseline", "list"]):
            self.assertEqual(self.result(*command, other / "project.toml"), self.result(*command, self.config), command)
        before = self.result("workspace", "check", other / "project.toml")["events"]
        self.cli("audit", other / "project.toml", "--no-snapshot", code=3)
        self.assertEqual(self.result("workspace", "check", other / "project.toml")["events"], before)

    def test_altered_export_is_refused(self):
        self.cli("import", self.config, self.folder)
        target = self.base / "portable.zip"
        self.cli("export", self.config, target)
        with zipfile.ZipFile(target) as source:
            content = {n: source.read(n) for n in source.namelist()}
        name = "records/claim.jsonl"
        bad = archive.write_zip(self.base / "bad.zip", {**content, name: content[name].replace(b"14 days", b"15 days")})
        other = self.base / "other"
        other.mkdir()
        shutil.copyfile(self.config, other / "project.toml")
        self.cli("init", other / "project.toml")
        self.cli("import", other / "project.toml", bad, code=2)
        self.assertIn(name, self.stderr)
        blob = next(n for n in content if n.startswith("blobs/"))
        missing = archive.write_zip(self.base / "missing.zip", {k: v for k, v in content.items() if k != blob})
        self.cli("import", other / "project.toml", missing, code=2)
        self.assertEqual(self.result("workspace", "check", other / "project.toml")["records"], {})


if __name__ == "__main__":
    unittest.main()
