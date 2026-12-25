"""Whether an earlier audit fits the sources that were chosen for it: what the preview finds, which sources it proposes, paths that lie in several sources, and the same audit once more with the right ones."""
from __future__ import annotations

from pathlib import Path
import shutil
import sys
import unittest
import unittest.mock

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests")]

from kazproof.app.importing import _said
from kazproof.project import load_project
from kazproof.report.arabic import sentence
from kazproof.storage.store import Store
from support import archive
from support.old import PAGES, SAID, OldCase, rows, write
from support.project import rule_toml, source_toml

STATES = [x[5] for x in SAID.values()]


class FitCase(OldCase):
    def fit(self, *words: object) -> dict:
        return self.result("import", self.config, self.archive, "--dry-run", *words)["fit"]

    def maps(self, found: dict) -> list[str]:
        return [x for k, v in found["proposal"]["all"].items() for x in ("--map", f"{k}={v}")]

    def store(self) -> Store:
        store = Store.open(load_project(self.config).state, readonly=True)
        self.addCleanup(store.close)
        return store


class PreviewTests(FitCase):
    def test_the_right_sources(self):
        found = self.fit(*self.MAP)
        self.assertEqual(found["found"], {"found": 2, "changed": 3, "absent": 1, "unread": 0, "unmapped": 0})
        self.assertEqual((found["evidence"]["found"], sum(found["evidence"].values())), (3, 3))
        self.assertIsNone(found["proposal"])
        self.assertEqual(found["warning"], "changed")  # The pages are there, and most of the sentences are not. That is told, but no other source is named.

    def test_wrong_sources_are_a_warning_with_the_right_ones(self):
        for words, why in (((), "unmapped"), (("--map", "documents=policy"), "absent"), (("--map", "documents=policy", "--map", "evidence=help"), "absent")):
            with self.subTest(words):
                found = self.fit(*words)
                self.assertEqual((found["warning"], found["found"]["found"]), (why, 0))
                self.assertEqual(found["proposal"]["all"], {"documents": "help", "evidence": "policy"})
                self.assertEqual((found["proposal"]["found"]["found"], found["proposal"]["evidence"]["found"]), (2, 3))
                told = self.cli("import", self.config, self.archive, "--dry-run", *words)
                self.assertIn("Of 6 old sentences, the words of 0 are in the chosen sources", told)
                self.assertIn("Warning: most of the old sentences were not found.", told)
                self.assertIn("--map documents=help --map evidence=policy", told)
                self.assertEqual(self.fit(*self.maps(found))["proposal"], None)
        self.assertEqual(self.result("workspace", "check", self.config)["records"].get("finding", 0), 0)  # It only looked.

    def test_sources_that_were_taken_are_not_proposed_again(self):
        """A mapping that finds nothing more is no better one, also if it needs a key less."""
        claims, findings = rows("Docs/", "Rules/")
        self.archive = write(self.base / "folders", claims, findings, name="folders")
        taken = ("--map", "Docs/=help", "--map", "Rules/=policy")
        for more in ((), ("--map", "documents=policy"), ("--map", "documents=help", "--map", "evidence=policy")):
            with self.subTest(more):
                found = self.fit(*taken, *more)
                self.assertEqual((found["found"]["found"], found["evidence"]["found"], found["proposal"]), (2, 3, None))
        proposed = self.fit("--map", "documents=policy")["proposal"]
        self.assertEqual((proposed["found"]["found"], proposed["evidence"]["found"]), (2, 3))
        again = self.fit(*self.maps({"proposal": proposed}))
        self.assertIsNone(again["proposal"])

    def test_more_places_of_evidence_are_a_reason_too(self):
        """All sentences are found already, and only the place of the rules is missing."""
        found = self.fit("--map", "documents=help")
        self.assertEqual((found["proposal"]["all"], found["proposal"]["found"]["found"], found["proposal"]["evidence"]["found"]), ({"documents": "help", "evidence": "policy"}, found["found"]["found"], 3))

    def test_a_warning_says_what_to_do(self):
        """The pages are there and were corrected since. Nobody can do anything about that, so it is told and is no warning."""
        told = self.cli("import", self.config, self.archive, "--dry-run", *self.MAP)
        self.assertNotIn("Warning", told)
        self.assertIn("Most of the old sentences are not on their pages now, although the pages are there. They were corrected since, or this is another version of the documents", told)
        self.assertIn("Warning: most of the old sentences were not found.", self.cli("import", self.config, self.archive, "--dry-run", "--map", "documents=policy"))

    def test_two_sources_that_fit_alike(self):
        shutil.copytree(self.base / "help", self.base / "copy")
        self.configure(source_toml("policy", role="obligation"), source_toml("help"), source_toml("copy"))
        self.check()
        found = self.fit("--map", "evidence=policy")
        self.assertIsNone(found["proposal"])
        self.assertEqual(found["warning"], "unmapped")

    def test_a_project_that_nothing_was_read_for(self):
        self.write("fresh/project.toml", (self.base / "project.toml").read_text(encoding="utf-8"))
        for name, text in PAGES.items():
            self.write(f"fresh/{name}", text)
        config = self.base / "fresh/project.toml"
        self.cli("init", config)
        found = self.result("import", config, self.archive, "--dry-run")["fit"]
        self.assertEqual((found["captured"], found["warning"]), (False, "never_read"))
        self.assertIn("No source was read yet", self.cli("import", config, self.archive, "--dry-run"))

    def test_the_import_itself_says_it_too(self):
        told = self.cli("import", self.config, self.archive, "--map", "documents=policy")
        self.assertIn("Warning: most of the old sentences were not found.", told)


class SeveralTests(FitCase):
    """One audit of a whole product, with its folders in several sources."""

    def setUp(self):
        super().setUp()
        self.write("site/en/index.md", "# Shop\n\nEvery parcel travels for 3 days.\n")
        self.configure(source_toml("policy", role="obligation", extra='approval = "approved"'), source_toml("help", extra='locales = { ar = ["ar/**"] }'), source_toml("site"), rules=rule_toml("shop", "obligation", "all", ["policy"], ["help", "site"], True))
        claims, findings = rows("Docs/Help/", "Docs/Rules/")
        claims.append(archive.claim("C11", "Docs/Site/en/index.md", 3, "Every parcel travels for 3 days.", "FALSE", ["Docs/Rules/rules.md:7"], question="obligation"))
        findings.append(dict(id="F-11", claim_id="C11", severity="Low", fix_in="docs", topic="Old point 11"))
        self.archive = write(self.base / "whole", claims, findings, name="whole")
        self.check()

    WHOLE = ("--map", "Docs/Help/=help", "--map", "Docs/Rules/=policy", "--map", "Docs/Site/=site")

    def test_no_single_source_fits_and_three_together_do(self):
        found = self.fit()
        self.assertEqual(found["proposal"]["all"], {"Docs/Help/": "help", "Docs/Rules/": "policy", "Docs/Site/": "site"})
        self.assertEqual(found["proposal"]["found"]["found"], 3)
        self.bring(*self.maps(found))
        self.check()
        told = self.earlier()
        self.assertEqual([x["became"] for x in told["findings"]], [*STATES, "stands"])
        self.assertEqual([x["places"][0]["place"] for x in told["findings"]][-2:], ["help/en/delivery.md:5", "site/en/index.md:3"])
        with self.store() as store:
            self.assertEqual({(s.source, s.path) for s in store.heads("selector") if s.form == "lines"}, {("source:policy", "rules.md")})
            self.assertEqual(next(store.heads("decision", method="import")).citations[0].partition(":")[0], "Docs/Rules/rules.md")  # What the audit wrote stays as it was.
        self.assertEqual(self.result("workspace", "check", self.config)["problems"], [])

    def test_the_longest_beginning_counts(self):
        self.assertEqual(self.fit("--map", "Docs/=policy", *self.WHOLE)["found"]["found"], 3)
        self.bring("--map", "Docs/=policy", *self.WHOLE)  # The import itself follows the same rule as its preview.
        self.assertEqual([x["places"][0]["place"] for x in self.earlier()["findings"]][-2:], ["help/en/delivery.md:5", "site/en/index.md:3"])

    def test_a_folder_inside_of_the_source(self):
        claims, findings = rows()
        self.archive = write(self.base / "inner", [{**x, "doc": x["doc"].removeprefix("en/")} for x in claims if x["lang"] == "en"], [x for x in findings if x["id"] != "F-3"], name="inner")
        found = self.fit("--map", "evidence=policy")
        self.assertEqual(found["proposal"]["all"], {"documents": "help/en/", "evidence": "policy"})
        for way in ("help/en/", "help/en"):
            self.assertEqual(self.fit("--map", f"documents={way}", "--map", "evidence=policy")["found"]["found"], 2)

    def test_what_the_import_refuses(self):
        for given, why in (("Docs/Hlep/=help", "no path of the earlier audit begins with it"), ("../=help", "the beginning of a path"), ("Docs/Help/=nix", "unknown source nix"), ("Docs/Help/=help/../x", "a folder inside of the source help"), ("Docs/Help/=nix/en", "unknown source nix")):
            with self.subTest(given):
                self.cli("import", self.config, self.archive, "--map", given, "--dry-run", code=2)
                self.assertIn(why, self.stderr)
        note = "--map names shop, which this earlier audit does not use."
        self.assertIn(note, self.result("import", self.config, self.archive, "--map", "shop=help", "--dry-run")["notes"])
        self.assertTrue(sentence(note))

    def test_a_damaged_row_still_keeps_everything_out(self):
        path = self.archive / "claims.jsonl"
        path.write_bytes(path.read_bytes().replace(b'"line": 5', b'"line": 0', 1))
        self.cli("import", self.config, self.archive, *self.WHOLE, code=2)
        self.assertIn("does not match its declared digest", self.stderr)


class AgainTests(FitCase):
    """The audit is here already, and somebody finds out that the sources were wrong."""

    def test_the_same_audit_moves_to_the_right_sources(self):
        self.bring("--map", "documents=policy")
        self.check()
        self.assertEqual(self.earlier()["counts"], {"gone": 6})
        self.cli("review", "triage", self.config, self.of("F-2"), "--status", "triaged", "--reason", "It is real", "--actor", "Rana")
        would = self.result("import", self.config, self.archive, *self.MAP, "--dry-run")
        self.assertEqual((would["moved"], would["activated"]), (6, False))
        self.assertEqual(self.earlier()["counts"], {"gone": 6})  # The preview changed nothing.
        self.bring()
        self.check()
        self.assertEqual([x["became"] for x in self.earlier()["findings"]], STATES)
        self.assertEqual({x["number"]: x["status"] for x in self.earlier()["findings"]}["F-2"], "triaged")  # What a person said stays.
        self.assertIn("policy/rules.md:5", self.cli("review", "show", self.config, self.of("F-2"), code=None))
        self.assertEqual(self.result("status", self.config, code=None)["waiting"]["kinds"].get("recheck", 0), 0)
        self.assertEqual(self.result("workspace", "check", self.config)["problems"], [])
        self.assertTrue(self.result("import", self.config, self.archive, *self.MAP)["already_imported"])

    def test_there_and_back(self):
        for words, counts in ((self.MAP, {"stands": 2, "changed": 3, "gone": 1}), (("--map", "documents=policy"), {"gone": 6}), (self.MAP, {"stands": 2, "changed": 3, "gone": 1})):
            self.bring(*words)
            self.assertEqual(self.earlier()["counts"], counts)
        with self.store() as store:
            live = [b for b in store.heads("binding") if b.role != "none"]
            self.assertEqual({store.get(b.selector).source for b in live}, {"source:policy"})
            self.assertEqual(len(live), 6)

    def test_an_answer_of_a_person_stays(self):
        self.bring()
        self.check()
        self.cli("review", "decide", self.config, self.seen("F-1")["decision"], "--verdict", "contradicted", "--reason", "The rules say 21 days", "--actor", "Rana", code=None)
        self.bring("--map", "documents=policy", "--map", "evidence=policy")
        self.bring()
        self.check()
        with self.store() as store:
            told = [d.reason for d in store.heads("decision", basis="reviewed")]
        self.assertEqual(told, ["The rules say 21 days"])

    def test_evidence_that_somebody_took_away_stays_away(self):
        self.bring("--map", "documents=policy", "--map", "evidence=policy")
        claim = self.seen("F-2")["claim"]
        named = lambda: [x["selector"] for x in self.result("review", "show", self.config, claim, code=None)["links"]]  # noqa: E731
        self.cli("review", "unlink", self.config, claim, "--selector", *named(), "--reason", "It is about something else", "--actor", "Omar")
        self.bring()
        self.assertEqual(named(), [])
        self.assertEqual([x["became"] for x in self.earlier()["findings"]], STATES)

    def links(self, number: str) -> set[str]:
        return {x["place"] for x in self.result("review", "show", self.config, self.seen(number)["claim"], code=None)["links"]}

    def move(self) -> None:
        """The project goes to another computer with an exchange file."""
        out = self.base.parent / f"{self.base.name}-moved.zip"
        self.addCleanup(out.unlink, True)
        self.cli("export", self.config, out)
        shutil.rmtree(self.base / ".kazproof")
        self.cli("init", self.config)
        self.cli("import", self.config, out, "--actor", "Omar")
        self.check()

    def test_what_a_person_took_away_on_another_computer_stays_away(self):
        """An exchange file brings the whole history in one event. What people did there is no part of the audit."""
        self.bring("--map", "documents=policy", "--map", "evidence=policy")
        self.cli("review", "unlink", self.config, self.seen("F-2")["claim"], "--reason", "It is about something else", "--actor", "Omar")
        self.move()
        self.bring()
        self.assertEqual(self.links("F-2"), set())
        self.assertEqual([x["became"] for x in self.earlier()["findings"]], STATES)

    def test_what_a_person_named_on_another_computer_stays(self):
        self.bring("--map", "documents=policy", "--map", "evidence=help")
        self.cli("review", "link", self.config, self.seen("F-1")["claim"], "--source", "policy", "--path", "rules.md", "--quote", "We deliver every chair within 5 days.", "--reason", "This is meant", "--actor", "Omar")
        self.move()
        self.assertEqual(self.links("F-1"), {"help/rules.md:3", "policy/rules.md We deliver every chair within 5 days."})
        self.bring()
        self.assertEqual(self.links("F-1"), {"policy/rules.md:3", "policy/rules.md We deliver every chair within 5 days."})  # Only the place that the audit had named in the wrong source is gone.

    def test_another_audit_is_no_move(self):
        self.bring()
        self.check()
        claims, findings = rows()
        self.archive = write(self.base / "other", [{**claims[0], "claim": "You can return a chair within 60 days."}, *claims[1:]], findings)
        self.cli("import", self.config, self.archive, "--map", "documents=policy", code=2)
        self.assertIn("changed in this workspace since the earlier import", self.stderr)


class FurtherTests(FitCase):
    """The earlier tool went on meanwhile, so its archive has more passes than the one that is here, and the sources were wrong at first."""

    WRONG = ("--map", "documents=policy", "--map", "evidence=policy")

    def passes(self, number: int) -> Path:
        """November finds that the point about 9 EUR was right and sees a new one. December finds the new one right as well."""
        first, found = rows()
        more = [*first[:1], {**first[1], "verdict": "TRUE"}, *first[2:], archive.claim("C20", "en/delivery.md", 7, "We answer within 2 days.", "FALSE", ["rules.md:7"], "en", question="obligation")]
        listed = [x for x in found if x["id"] != "F-2"]
        new = dict(id="F-20", claim_id="C20", severity="High", fix_in="docs", topic="Old point 20", actual="Found in November.", suggested_fix="")
        steps = [(first, found), (more, [*listed, new]), ([*more[:-1], {**more[-1], "verdict": "TRUE"}], listed)][:number]
        files, items = {}, []
        for n, (claims, findings) in enumerate(steps):
            members = {k: f"{n}{k}.jsonl" if n else f"{k}.jsonl" for k in ("claims", "findings", "withdrawals")}
            files |= {members["claims"]: archive.jsonl(claims), members["findings"]: archive.jsonl(findings), members["withdrawals"]: archive.jsonl([])}
            items.append({"id": f"pass-{n}", "performed_at": f"2026-1{n}-10T00:00:00Z", "scope": "full", "members": members, **({"predecessor": f"pass-{n - 1}"} if n else {})})
        return archive.write_folder(self.base / f"passes-{number}", archive.build(files, archive="october", namespaces={}, owners={}, passes=items))

    def grow(self, number: int, *words: object, code: int = 0) -> str:
        self.archive = self.passes(number)
        return self.cli("import", self.config, self.archive, *(words or self.MAP), "--actor", "Rana", code=code)

    def told(self) -> dict[str, dict]:
        """What the project knows from the earlier audit."""
        with self.store() as store:
            return {x.id: _said(x) for kind in ("claim", "occurrence", "decision", "finding", "binding", "coverage") for x in store.heads(kind) if getattr(x, "origin", None) and x.origin.namespace == "october" or kind == "binding" and x.role != "none"}

    def fresh(self) -> None:
        shutil.rmtree(self.base / ".kazproof")
        self.cli("init", self.config)

    def test_a_further_pass_goes_on_after_the_move(self):
        for number in (2, 3):
            self.fresh()
            self.grow(number)
            self.check()
            wanted = self.told()
            for steps in ("moved before", "moved with it", "one after the other"):
                with self.subTest(steps, number=number):
                    self.fresh()
                    self.grow(1, *self.WRONG)
                    self.check()
                    if steps == "moved before":
                        self.grow(1)
                        self.check()
                    if steps == "one after the other":
                        self.grow(2)
                    would = self.result("import", self.config, self.passes(number), *self.MAP, "--dry-run")
                    self.assertEqual(would.get("moved", 0), 6 if steps == "moved with it" else 0)
                    self.grow(number)
                    self.assertIn("This input was imported before", self.grow(number))
                    self.check()
                    self.assertEqual(self.told(), wanted)
                    self.assertEqual({x["number"]: x["status"] for x in self.earlier()["findings"]}, {"F-1": "open", "F-2": "closed", "F-3": "open", "F-4": "open", "F-5": "open", "F-10": "open", "F-20": "open" if number == 2 else "closed"})
                    self.assertEqual({x["number"]: x["became"] for x in self.earlier()["findings"]}, {**{k: v[5] for k, v in SAID.items()}, "F-20": "changed"})
                    self.assertEqual(self.result("workspace", "check", self.config)["problems"], [])

    def test_the_whole_of_it_moves_once_more(self):
        self.grow(1, *self.WRONG)
        self.grow(2)
        self.assertIn("7 statements lie in the chosen ones now", self.grow(2, *self.WRONG))
        self.assertEqual(set(self.earlier()["counts"]), {"gone"})

    def test_what_a_person_decided_is_not_written_over(self):
        self.grow(1, *self.WRONG)
        self.check()
        self.cli("review", "triage", self.config, self.of("F-2"), "--status", "triaged", "--reason", "It is real", "--actor", "Rana")
        before = self.told()
        self.grow(2, code=2)
        self.assertIn("1 records changed in this workspace since the earlier import: F-2. Review them", self.stderr)
        self.assertEqual(self.told(), before)
        self.assertIn("Nothing was interrupted", self.cli("resume", self.config))
        self.assertIn("1 record stays as it is here, because somebody or a check changed it since: F-2", self.grow(2, *self.MAP, "--keep-local"))
        self.assertEqual({x["number"]: x["status"] for x in self.earlier()["findings"]}["F-2"], "triaged")
        self.assertIn("F-20", {x["number"] for x in self.earlier()["findings"]})

    def test_another_audit_that_has_more_is_no_move(self):
        self.grow(1, *self.WRONG)
        self.check()
        claims, findings = rows()
        with unittest.mock.patch(f"{__name__}.rows", lambda: ([{**claims[0], "claim": "You can return a chair within 60 days."}, *claims[1:]], findings)):
            self.grow(2, code=2)
        self.assertIn("changed in this workspace since the earlier import", self.stderr)


if __name__ == "__main__":
    unittest.main()
