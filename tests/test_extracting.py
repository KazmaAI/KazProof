"""Statements of whole pages as records: where they apply, what survives an edit and what a person decided."""
from __future__ import annotations

import json
from pathlib import Path
import random
import shutil
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests")]

from kazproof.app import extracting
from kazproof.domain import records as r
from kazproof.project import load_project
from kazproof.storage.store import Store
from support.project import ProjectCase, rule_toml, source_toml

TERMS = """
[[terms]]
id = "basic"
names = { en = ["Basic"], ar = ["الأساسية"] }
scope = { plan = "basic" }

[[terms]]
id = "pro"
names = { en = ["Pro"], ar = ["الاحترافية"] }
scope = { plan = "pro" }
"""
GUIDE = """---
title: Exports
product: exports
effective: 2027-07-01
---

# Exports

Basic keeps exports for 30 days. Exports contain at most 5000 rows.

## Pro plan

Exports are kept for 90 days, except on Basic.

| Plan | Rows |
|---|---|
| Basic | 100 |
| Pro | 5,000 |

- Open the menu.
- Welcome!
"""


class ExtractionCase(ProjectCase):
    def setUp(self):
        super().setUp()
        self.configure(source_toml("help", extra='locales = { ar = ["ar/**"] }'), source_toml("policy", role="obligation", extra='approval = "approved"'),
                       rules=TERMS + rule_toml("policy", "obligation", "help", ["policy"], ["help"], True))
        self.write("policy/rules.md", "# Policy\n\nBasic exports are kept for 30 days.\n")
        self.write("help/guide.md", GUIDE)
        self.cli("init", self.config)

    def read(self, code: int = 0) -> dict:
        self.cli("snapshot", self.config)
        return self.result("extract", self.config, code=code)

    def rows(self, **wanted) -> list[dict]:
        found = self.result("statements", self.config)["statements"]
        return [x for x in found if all(x[k] == v for k, v in wanted.items())]

    def one(self, text: str) -> dict:
        found = [x for x in self.rows() if text in x["text"]]
        self.assertEqual(len(found), 1, (text, [x["text"] for x in found]))
        return found[0]

    def edit(self, old: str, new: str, name: str = "help/guide.md") -> None:
        text = (self.base / name).read_text(encoding="utf-8")
        self.assertEqual(text.count(old), 1, old)
        self.write(name, text.replace(old, new))

    def store(self) -> Store:
        store = Store.open(load_project(self.config).state, readonly=True)
        self.addCleanup(store.close)
        return store

    def bind(self, text: str, quote: str = "Basic exports are kept for 30 days.") -> str:
        """Evidence for an extracted statement, as a reviewer would add it."""
        claim = self.one(text)["claim"]
        with Store.open(load_project(self.config).state) as store, store.change("test", actor="tester") as change:
            selector = change.save(r.Selector(id="selector:policy", rev=1, project=store.project, source="source:policy", form="quote", path="rules.md", quote=quote,
                                              scope=r.Scope(dims=store.get(claim).scope.dims)))
            change.save(r.Binding(id=r.make_id("binding", claim, selector.id, "obligation"), rev=1, project=store.project, claim=claim, selector=selector.id, question="obligation"))
        return claim


class ReadingTests(ExtractionCase):
    def test_scope_comes_from_the_nearest_mention(self):
        self.read()
        scopes = {x["text"]: x["scope"]["dims"].get("plan") for x in self.rows(source="help")}
        self.assertEqual(scopes["Basic keeps exports for 30 days."], ["basic"])
        self.assertIsNone(scopes["Exports contain at most 5000 rows."])
        self.assertEqual(scopes["Exports are kept for 90 days, except on Basic."], ["pro"])  # The exception does not limit it to Basic.
        self.assertEqual((scopes["Basic › Rows: 100"], scopes["Pro › Rows: 5,000"]), (["basic"], ["pro"]))
        item = self.one("at most 5000")
        self.assertEqual((item["scope"]["dims"], item["scope"]["effective_from"]), ({"product": ["exports"]}, "2027-07-01T00:00:00Z"))
        self.assertEqual((item["predicate"]["operator"], item["predicate"]["value"], item["predicate"]["unit"]), ("le", 5000, "row"))
        self.assertEqual({x["disposition"] for x in self.rows() if x["text"] == "Welcome!"}, {"narrative"})

    def test_arabic_page(self):
        self.write("help/ar/guide.md", "# التصدير\n\nساري من: 1 يوليو 2027\n\nتحتفظ الخطة الأساسية بالملفات لمدة 30 يومًا.\n")
        self.read()
        item = self.one("تحتفظ")
        self.assertEqual((item["scope"]["dims"], item["scope"]["effective_from"], item["predicate"]["value"], item["predicate"]["unit"]),
                         ({"plan": ["basic"]}, "2027-07-01T00:00:00Z", 30, "day"))

    def test_parts_belong_to_their_sentence(self):
        self.write("help/guide.md", "Members can export reports and delete drafts, except on trial plans.\n")
        self.read()
        rows = self.rows(source="help")
        self.assertEqual([x["text"] for x in rows], ["Members can export reports", "[Members can] delete drafts"])
        store = self.store()
        parent = store.get(rows[0]["parent"])
        self.assertEqual({x["parent"] for x in rows}, {parent.id})
        self.assertEqual(parent.text, "Members can export reports and delete drafts, except on trial plans.")
        self.assertEqual({tuple(x["exceptions"]) for x in rows}, {("except on trial plans",)})
        self.assertFalse(store.referrers(parent.id, kind="occurrence"))  # Counted once, as its parts.

    def test_state_and_document_of_a_page(self):
        self.write("help/old.md", "---\nid: export-policy\nstatus: archived\nversion: '1'\n---\n\nExports are kept for 7 days.\n")
        self.write("help/next.html", '<html><head><meta name="status" content="draft"></head><body><p>This policy applies from 1 September 2027.</p><p>Exports are kept for 9 days.</p></body></html>')
        self.read()
        self.assertEqual((self.one("7 days")["state"], self.one("7 days")["scope"]["dims"]["version"]), ("archived", ["1"]))
        self.assertEqual((self.one("9 days")["state"], self.one("9 days")["scope"]["effective_from"]), ("draft", "2027-09-01T00:00:00Z"))

    def test_recorded_statements_are_not_repeated(self):
        self.write("help/guide.md", "Run `export --days 7` to save the records.\n\nExports are kept for 30 days and links expire after 7 days.\n")
        self.write("claims.toml", 'schema = 1\n[[claims]]\nid = "run"\ntext = "Run `export --days 7` to save the records."\n[[claims.occurrences]]\nsource = "help"\npath = "guide.md"\n'
                   '[[claims]]\nid = "both"\ntext = "Exports are kept for 30 days and links expire after 7 days."\n[[claims.occurrences]]\nsource = "help"\npath = "guide.md"\n')
        self.cli("snapshot", self.config)
        self.cli("claims", self.config, self.base / "claims.toml")
        self.assertEqual(self.read()["changes"], {"new": 1, "recorded": 3})  # The policy has one more.
        self.assertEqual(len(self.rows(source="help")), 2)

    def test_what_cannot_be_read_is_a_gap(self):
        self.write("help/broken.md", "Text.\n\n{% include 'x' %}\n\n```\nnever closed\n")
        self.write("help/image.html", b"\x00\x01\x02binary")
        done = self.read(code=3)
        self.assertEqual({(x["subject"].split()[0], x["reason"]) for x in done["gaps"]}, {("broken.md", "unsupported"), ("broken.md", "malformed"), ("image.html", "unreadable")})


class RereadingTests(ExtractionCase):
    def events(self) -> int:
        return self.store().last_event()[0]

    def test_second_reading_writes_nothing(self):
        self.read()
        before = self.events()
        done = self.read()
        self.assertEqual((done["changes"], done["pages"]), ({}, {"unchanged": 2}))
        self.assertEqual(self.events(), before)

    def test_edited_value_keeps_place_and_evidence(self):
        self.read()
        self.bind("Basic keeps")
        self.cli("watch", self.config)
        old = self.one("Basic keeps")
        self.edit("keeps exports for 30 days", "keeps exports for 60 days")
        planned = self.result("impact", self.config, code=1)
        self.assertEqual(self.one("Basic keeps"), old)  # A preview changes nothing.
        done = self.result("watch", self.config, code=1)
        self.assertEqual([(x["before"], x["after"], x["text"]) for x in done["direct"]], [("supported", "contradicted", "Basic keeps exports for 60 days.")])
        self.assertEqual([planned[k] for k in ("direct", "gaps", "standing", "assessed")], [done[k] for k in ("direct", "gaps", "standing", "assessed")])
        new = self.one("Basic keeps")
        self.assertEqual((new["occurrence"], new["evidence"]), (old["occurrence"], 1))
        self.assertNotEqual(new["claim"], old["claim"])
        lineage = self.store().get(new["claim"]).lineage
        self.assertEqual([(x.relation, x.source.partition("@")[0]) for x in lineage], [("revised", old["claim"])])
        self.edit("60 days", "30 days")  # The earlier wording is the earlier claim again.
        self.cli("watch", self.config)
        self.assertEqual(self.one("Basic keeps")["claim"], old["claim"])

    def test_insertion_above_changes_no_statement(self):
        self.read()
        before = {x["occurrence"]: x["claim"] for x in self.rows()}
        self.edit("# Exports\n", "# Exports\n\nReports are separate files.\n")
        self.assertEqual(self.read()["changes"], {"new": 1})
        after = {x["occurrence"]: x["claim"] for x in self.rows()}
        self.assertEqual({k: after[k] for k in before}, before)

    def test_new_statement_is_named_as_uncovered(self):
        self.read()
        self.cli("watch", self.config)
        self.edit("# Exports\n", "# Exports\n\nReports are separate files.\n")
        gaps = self.result("watch", self.config)["gaps"]
        self.assertEqual([(x["path"], x["after"], x["reason"]) for x in gaps], [("guide.md", "Reports are separate files.", "1 statement without evidence")])

    def test_removed_statement_asks_only_if_something_depends_on_it(self):
        self.read()
        self.bind("Basic keeps")
        self.cli("watch", self.config)
        self.edit("Basic keeps exports for 30 days. Exports contain at most 5000 rows.", "Nothing is certain.")
        done = self.result("watch", self.config, code=1)
        self.assertEqual([(x["state"], x["text"]) for x in done["direct"]], [("gone", "Basic keeps exports for 30 days.")])
        self.assertFalse([x for x in self.rows() if "5000" in x["text"]])
        waiting = self.result("review", "list", self.config)["items"]
        self.assertEqual([x["kind"] for x in waiting if x["kind"] == "recheck"], ["recheck"])
        self.cli("review", "remove", self.config, self.one("Basic keeps")["occurrence"], "--reason", "obsolete", "--actor", "sam")
        self.assertFalse([x for x in self.rows() if "Basic keeps" in x["text"]])
        self.assertEqual(self.result("watch", self.config)["direct"], [])
        self.assertFalse([x for x in self.result("review", "list", self.config)["items"] if x["kind"] == "recheck"])
        present = self.one("Exports are kept for 90")["occurrence"]
        self.assertIn("still in its document", self.cli("review", "remove", self.config, present, "--reason", "x", "--actor", "sam", code=2) + self.stderr)

    def test_renamed_page_keeps_its_statements(self):
        self.read()
        before = {(x["occurrence"], x["claim"]) for x in self.rows()}
        (self.base / "help/guide.md").rename(self.base / "help/exports.md")
        self.read()
        self.assertEqual({(x["occurrence"], x["claim"]) for x in self.rows()}, before)
        self.assertEqual({x["path"] for x in self.rows(source="help")}, {"exports.md"})
        (self.base / "help/exports.md").unlink()
        self.assertEqual(self.read()["pages"], {"gone": 1, "unchanged": 1})
        self.assertFalse(self.rows(source="help"))

    def test_classification_stays_until_the_text_changes(self):
        self.write("help/guide.md", "Fast and simple.\n")
        self.read()
        item = self.one("simple")
        self.assertEqual(item["disposition"], "unclassified")
        self.assertEqual([x["kind"] for x in self.result("review", "list", self.config)["items"]], ["unclassified"])
        self.cli("review", "classify", self.config, item["occurrence"], "--as", "narrative", "--reason", "a slogan", "--actor", "sam")
        self.edit("Fast", "# News\n\nFast")
        self.assertEqual(self.read()["changes"], {"context": 1})
        self.assertEqual(self.one("simple")["disposition"], "narrative")
        self.edit("simple", "very simple")
        self.read()
        self.assertNotEqual(self.one("simple")["disposition"], "narrative")

    def test_interrupted_reading_continues(self):
        for number in range(5):
            self.write(f"help/page-{number}.md", f"# Page {number}\n\nItem {number} costs ${number + 1}.\n")
        self.cli("snapshot", self.config)
        shutil.copytree(self.base, self.base.parent / f"{self.base.name}-twin")
        twin = self.base.parent / f"{self.base.name}-twin"
        self.addCleanup(shutil.rmtree, twin)
        self.cli("extract", twin / "project.toml")
        original, calls = extracting.PageWriter.write, iter(range(100))

        def failing(writer, *args):
            if next(calls) == 4:
                raise KeyboardInterrupt
            return original(writer, *args)
        with patch.object(extracting, "PAGES", 2), patch.object(extracting.PageWriter, "write", failing):
            self.cli("extract", self.config, code=130)
        self.assertLess(len(self.rows()), len(self.result("statements", twin / "project.toml")["statements"]))
        self.cli("extract", self.config)
        self.assertEqual(self.rows(), self.result("statements", twin / "project.toml")["statements"])
        self.assertEqual(self.store().problems(), [])

    def test_random_edits_agree_with_a_reading_from_scratch(self):
        """Following edits step by step ends with the same statements at the same places as a new workspace."""
        sentences = ["Basic keeps exports for {} days.", "Exports contain at most {} rows.", "Only owners can delete exports.", "Open the menu.", "Pro costs ${} a month.",
                     "Links expire after {} hours and drafts are kept.", "Welcome!", "- Guests can read file {}.", "## Section {}"]
        for seed in range(6):
            chance = random.Random(seed)
            line = lambda: chance.choice(sentences).format(chance.choice((1, 7, 30, 5000)))  # noqa: E731
            pages = {f"p{n}.md": [line() for _ in range(6)] for n in range(3)}
            for _ in range(5):
                name = chance.choice(list(pages))
                action = chance.randrange(5)
                body = pages[name]
                if action == 0:
                    body.insert(chance.randrange(len(body) + 1), line())
                elif action == 1 and len(body) > 1:
                    body.pop(chance.randrange(len(body)))
                elif action == 2:
                    body[chance.randrange(len(body))] = line()
                elif action == 3:
                    chance.shuffle(body)
                else:
                    pages[f"r{chance.randrange(100)}.md"] = pages.pop(name)
                shutil.rmtree(self.base / "help")
                for path, lines in pages.items():
                    self.write(f"help/{path}", "\n\n".join(lines) + "\n")
                self.read()
            found = lambda config: sorted((x["path"], x["byte"], x["claim"]) for x in self.result("statements", config, "--source", "help")["statements"])  # noqa: E731
            fresh = self.write(f"fresh-{seed}.toml", self.config.read_text(encoding="utf-8").replace("schema = 1", f'schema = 1\nstate = "fresh-{seed}"'))
            for command in ("init", "snapshot", "extract"):
                self.cli(command, fresh)
            self.assertEqual(found(self.config), found(fresh), seed)
            self.assertEqual(self.store().problems(), [])


class StandingTests(ExtractionCase):
    def test_a_clean_state_needs_every_statement(self):
        self.write("help/guide.md", "Basic keeps exports for 30 days.\n\nWelcome!\n\nFast and simple.\n")
        self.read()
        self.bind("Basic keeps")
        self.cli("watch", self.config)
        state = self.result("audit", self.config, code=3)["state"]
        self.assertEqual((state["unlinked"], state["unclassified"]), (1, 1))  # Only the slogan. A policy sentence is evidence itself, and a greeting needs nothing.
        self.cli("baseline", "freeze", self.config, "--actor", "ada")
        message = self.cli("baseline", "promote", self.config, "--approver", "sam", code=1)
        self.assertIn("statements that nobody classified", message)
        self.assertNotIn("pages that nobody reviewed", message)

    def test_preview_never_stores_anything(self):
        self.read()
        self.cli("watch", self.config)
        state = load_project(self.config).state
        with Store.open(state) as store:
            before = store.last_event()
            with store.preview():
                with store.change("test", actor="tester") as change:
                    change.save(r.Claim(id="claim:x", rev=1, project=store.project, text="x", language="en"))
                self.assertIsNotNone(store.find("claim:x"))
                with self.assertRaises(RuntimeError), store.change("test", actor="tester") as change:
                    change.save(r.Claim(id="claim:y", rev=1, project=store.project, text="y", language="en"))
                    raise RuntimeError
                self.assertIsNone(store.find("claim:y"))
                self.assertIsNotNone(store.find("claim:x"))
            self.assertIsNone(store.find("claim:x"))
            self.assertEqual(store.last_event(), before)
            self.assertEqual(store.problems(), [])
            with store.change("test", actor="tester") as change:
                change.save(r.Claim(id="claim:x", rev=1, project=store.project, text="x", language="en"))
            self.assertIsNotNone(store.find("claim:x"))


if __name__ == "__main__":
    unittest.main()
