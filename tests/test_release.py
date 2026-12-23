"""One release over all its surfaces: product, policy, guide, translations, an old edition and the site. Expected results are written by hand."""
from __future__ import annotations

from pathlib import Path
import runpy
import sys
import tempfile
import tomllib
from typing import Any
import unittest
from unittest.mock import patch
from urllib.parse import unquote

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests")]

from kazproof.project import load_project
from kazproof.sources import fetch
from kazproof.storage.store import Store
from support import reference, reported, web
from support.project import ProjectCase

BOOK = tomllib.loads((ROOT / "tests" / "fixtures" / "one-release-scenarios.toml").read_text(encoding="utf-8"))
SCENARIOS = {x["name"]: x for x in BOOK["scenario"]}
WHOLE = {"publication": "page", "translation": "version"}  # What the row calls a comparison of two whole pages.
SHOWN = {"open": "open", "awaiting_verification": "fixed"}
BUILD = runpy.run_path(str(ROOT / "examples" / "one-release" / "build.py"))["build"]
Table = dict[tuple[str, str, str], tuple[str, str]]


def table(rows: list[str]) -> Table:
    found = {}
    for row in rows:
        place, what, question, verdict, finding = row.split()
        assert (place, what, question) not in found, row
        found[place, what, question] = verdict, finding
    return found


class ReleaseCase(ProjectCase):
    def prepare(self, *extra: str, name: str = "release") -> None:
        """The usual state: everything compared, and a person has read the two French pages."""
        self.root = reference.copy(self.base / name, "one-release")
        self.config, self.extra = self.root / "project.toml", extra
        self.cli("init", self.config)
        self.cli("snapshot", self.config, *extra, code=None)
        self.cli("claims", self.config, self.root / "claims.toml")
        self.cli("watch", self.config, *extra, code=None)
        for item in self.result("review", "list", self.config)["items"]:
            if item["kind"] == "uncertain" and "/fr/" in item["place"]:
                self.cli("review", "decide", self.config, item["occurrence"], "--question", "translation", "--verdict", "supported", "--reason", "Read both pages", "--actor", "sam")

    def step(self, scenario: dict[str, Any]) -> None:
        if "after" in scenario:
            self.step(SCENARIOS[scenario["after"]])
        reference.apply(self.root, scenario)
        if scenario.get("rebuild"):
            BUILD(self.root)
        if scenario.get("claims"):
            self.cli("claims", self.config, self.root / "claims.toml", code=None)
        rows = self.result("watch", self.config, *self.extra, code=None)["direct"]
        with Store.open(load_project(self.config).state, readonly=True) as store:
            told: dict[str, list] = {}
            for finding in store.heads("finding"):
                for decision in finding.decisions if finding.status == "open" else ():
                    told.setdefault(decision, []).append((("High", "Medium", "Low").index(finding.severity), finding.severity, finding.owner))
        wrong = [x for x in rows if x["state"] in ("new", "revised") and x["after"] == "contradicted"]
        self.assertEqual([(x["severity"], x["owner"]) for x in wrong], [min(told[x["decision"]])[1:] for x in wrong], "the report says the same as the finding")
        self.assertEqual({x["owner"] for x in rows if x not in wrong}, {None} if len(rows) > len(wrong) else set())
        for action, *words in scenario.get("review", ()):
            self.person(action, *words)
            self.cli("watch", self.config, *self.extra, code=None)

    def person(self, action: str, *words: str) -> None:
        """Somebody works through the review list."""
        with Store.open(load_project(self.config).state, readonly=True) as store:
            if action == "remove":
                path, claim = words
                wanted = [o.id for o in store.heads("occurrence") if f"{o.source.partition(':')[2]}/{o.path}" == path and o.claim.startswith(f"claim:{claim}@")]
            else:
                verdict, question = words
                wanted = [d.occurrence.partition("@")[0] for d in store.heads("decision") if (d.question, d.verdict) == (question, "insufficient")]
        self.assertTrue(wanted)
        for item in wanted:
            self.cli("review", action, self.config, item, *(["--question", question, "--verdict", verdict] if action == "decide" else []), "--reason", "The board withdrew the promise", "--actor", "sam")

    def table(self) -> Table:
        waiting = {x["occurrence"] for x in self.result("review", "list", self.config)["items"] if x["kind"] == "recheck"}
        found: Table = {}
        with Store.open(load_project(self.config).state, readonly=True) as store:
            self.assertEqual(store.problems(), [])
            findings = {d: f for f in store.heads("finding") for d in f.decisions}
            for decision in store.heads("decision"):
                item = store.get(decision.occurrence.partition("@")[0])
                what = WHOLE.get(decision.question) or store.get(item.claim).id.partition(":")[2]
                place = item if decision.question != "publication" else store.get(store.referrers(item.claim.partition("@")[0], kind="binding")[0].selector)  # The page that readers get.
                key = f"{place.source.partition(':')[2]}/{place.path}", what, decision.question
                self.assertNotIn(key, found)
                finding = findings.get(decision.id)
                found[key] = ("removed" if item.state == "removed" else "waiting" if item.id in waiting else decision.verdict, f"{SHOWN.get(finding.status, finding.status)}:{finding.owner}" if finding else "-")
        return found


class ReleaseTests(ReleaseCase):
    maxDiff = None

    def test_every_place_has_its_answer_and_owner(self):
        usual = table(BOOK["usual"])
        for number, (name, scenario) in enumerate(SCENARIOS.items()):
            with self.subTest(name):
                self.prepare(name=f"release-{number}")
                self.assertEqual(self.table(), usual, "before")
                self.step(scenario)
                now = table(scenario["now"])
                self.assertLessEqual(now.keys(), usual.keys())
                self.assertEqual(self.table(), {**usual, **now})
                self.assertEqual(reported.reconcile(self, self.config).complete, scenario["exit"] != 3)
                self.cli("audit", self.config, "--no-snapshot", code=scenario["exit"])
                self.assertIn("No change", self.cli("watch", self.config, "--full", code=None))


    def test_reading_the_pages_changes_none_of_it(self):
        """The other sentences of the pages are listed as open. They never stand in for the recorded ones."""
        usual = table(BOOK["usual"])
        for number, name in enumerate(("the Regulated plan gets 14 days as well", "the guide was edited and the product is corrected later")):
            with self.subTest(name):
                self.prepare(name=f"read-{number}")
                self.cli("extract", self.config, code=None)
                self.cli("watch", self.config, code=None)
                self.assertEqual(self.table(), usual)
                self.assertGreater(self.result("audit", self.config, "--no-snapshot", code=3)["state"]["unlinked"], 0)
                self.step(SCENARIOS[name])
                self.assertEqual(self.table(), {**usual, **table(SCENARIOS[name]["now"])})


class PersonTests(ReleaseCase):
    def test_who_acts_on_what_a_person_saw(self):
        """No rule can read the French words. The finding of a person still belongs to somebody."""
        self.prepare()
        for place, question in (("guide/fr/delete.md", "translation"), ("site/fr/delete/index.html", "publication")):
            with Store.open(load_project(self.config).state, readonly=True) as store:
                item, = [o.id for o in store.heads("occurrence") if o.path.endswith("fr/delete.md") and any(d.question == question for d in store.referrers(o.id, kind="decision", role="occurrence"))]
            self.cli("review", "decide", self.config, item, "--question", question, "--verdict", "contradicted", "--reason", "It names the wrong people", "--actor", "sam")
            self.assertEqual(self.table()[place, "version" if question == "translation" else "page", question], ("contradicted", f"open:{question}"))

    def test_the_edited_sentence_in_the_guide(self):
        """A person confirms that the sentence was replaced. The broken promise itself stays open."""
        self.prepare()
        self.step(SCENARIOS["somebody edits the English guide instead of the product"])
        for place in ("occ:regulated.1", "occ:regulated.2"):
            self.cli("review", "remove", self.config, place, "--reason", "Replaced by 14 days", "--actor", "sam")
        self.cli("watch", self.config, code=None)
        now = self.table()
        self.assertEqual(now["guide/en/keep.md", "regulated", "behavior"], ("removed", "fixed:product"))
        self.assertEqual(now["policy/support.md", "duty", "behavior"], ("contradicted", "open:product"))
        self.assertEqual(now["guide/ar/keep.md", "regulated-ar", "behavior"], ("contradicted", "open:product"))
        said = self.cli("explain", self.config, "claim:duty")
        self.assertIn("finding for product: Medium  open", said)


class ServedTests(ReleaseCase):
    maxDiff = None

    def serve(self, name: str) -> None:
        folder, self.failing = self.base / name / "site", set()

        class Files(dict):
            def get(_, path: str, default: Any = None) -> Any:
                file = folder / unquote(path.lstrip("/")) / ("index.html" if path.endswith("/") else "")
                if path in self.failing:
                    return 503, web.HTML, b"<title>Later</title>"
                return ((200, {"Content-Type": "text/css"}, file.read_bytes()) if file.suffix == ".css" else file.read_bytes()) if file.is_file() else default
        self.web = web.Web({})
        self.web.pages = Files()
        self.addCleanup(self.web.close)
        allowed = tempfile.TemporaryDirectory()
        self.addCleanup(allowed.cleanup)
        self.allowed = Path(allowed.name) / "allowed.toml"
        self.allowed.write_text(f'schema = 1\nproject = "one-release"\n\n[[network]]\nsource = "site"\norigins = ["{self.web.address}"]\nuntil = "2099-12-31"\nprivate = true\n', encoding="utf-8")
        copy = reference.copy

        def served(target: Path, example: str) -> Path:
            root = copy(target, example)
            text = (root / "project.toml").read_text(encoding="utf-8")
            assert text.count('kind = "html"\nroot = "site"') == 1
            (root / "project.toml").write_text(text.replace('kind = "html"\nroot = "site"', f'kind = "live"\naddress = "{self.web.address}/"\nstart = ["en/keep/"]'), encoding="utf-8")
            return root
        with patch.object(reference, "copy", served), patch.object(fetch, "PAUSE", 0.0):
            self.prepare("--permissions", str(self.allowed), name=name)

    def test_a_page_that_nobody_can_fetch(self):
        usual = table(BOOK["usual"])
        for number, scenario in enumerate(BOOK["served"]):
            with self.subTest(scenario["name"]):
                self.serve(f"served-{number}")
                self.assertEqual(self.table(), usual)
                before = usual
                if "before" in scenario:
                    self.step(SCENARIOS[scenario["before"]])
                    before = {**usual, **table(SCENARIOS[scenario["before"]]["now"])}
                    self.assertEqual(self.table(), before)
                self.failing = set(scenario["fails"])
                self.cli("watch", self.config, *self.extra, code=3)
                self.assertEqual(self.table(), {**usual, **table(scenario["now"])})
                self.cli("audit", self.config, "--no-snapshot", *self.extra, code=scenario["exit"])
                self.failing = set()
                asked = len(self.web.requests)
                self.cli("snapshot", self.config, "--source", "site", "--retry", *self.extra)
                self.assertEqual({x for x in self.web.asked()[asked:] if x.endswith("/")}, set(scenario["fails"]), "only what was missing")
                self.cli("watch", self.config, "--no-snapshot", *self.extra, code=None)
                self.assertEqual(self.table(), before)


if __name__ == "__main__":
    unittest.main()
