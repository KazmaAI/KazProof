"""Statements of whole pages as records: where they apply, what survives an edit and what a person decided."""
from __future__ import annotations

from pathlib import Path
import random
import shutil
import sys
import time
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests")]

from kazproof.app import extracting
from kazproof.domain import records as r
from kazproof.project import load_project
from kazproof.storage.store import Store
from support import reported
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


class UnreadTests(ExtractionCase):
    def test_a_new_page_that_cannot_be_read_is_told(self):
        """A page that was read whole is not named again, one with parts that nobody read is."""
        self.read()
        self.cli("audit", self.config, code=None)
        self.write("help/whole.md", "# Notes\n")
        self.write("help/partly.pdf", "%PDF-1.4 nothing else")
        found = self.result("watch", self.config, code=None)
        self.assertEqual([(x["path"], x["reason"]) for x in found["gaps"]], [("partly.pdf", "new page without a recorded statement")])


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

    def by_hand(self, *texts: str, page: str = "guide.md") -> None:
        """A file of claims with these statements and nothing else."""
        self.write("claims.toml", "schema = 1\n" + "".join(f'[[claims]]\nid = "hand-{n}"\ntext = "{t}"\n[[claims.occurrences]]\nsource = "help"\npath = "{page}"\n' for n, t in enumerate(texts)))
        self.cli("claims", self.config, self.base / "claims.toml")

    def told(self) -> list[tuple[str, str, bool]]:
        return sorted((x["path"], x["text"], x["method"] == "extracted") for x in self.rows(source="help"))

    def test_the_order_of_reading_and_recording_does_not_matter(self):
        self.write("help/guide.md", "# Exports\n\nExports are kept for 30 days.\n\nLinks expire after 7 days.\n")
        self.write("help/other.md", "# Other\n\nLinks expire after 7 days.\n")
        self.read()
        self.by_hand("Exports are kept for 30 days.")
        self.assertEqual(self.read()["pages"], {"read": 1, "unchanged": 2}, "only the page with the recorded statement is read again")
        expected = [("guide.md", "Exports are kept for 30 days.", False), ("guide.md", "Links expire after 7 days.", True), ("other.md", "Links expire after 7 days.", True)]
        self.assertEqual(self.told(), expected)
        self.assertEqual(self.read()["pages"], {"unchanged": 3})
        self.by_hand("Links expire after 7 days.")
        self.read()
        self.assertEqual(self.told(), [(p, t, h if t.startswith("Links") and p == "other.md" else t.startswith("Exports")) for p, t, h in expected], "a statement that the author took out of the file is read from the page again")

    def test_a_recorded_statement_is_found_where_it_stands_now(self):
        self.write("help/guide.md", "# Exports\n\nExports are kept for 30 days.\n\nLinks expire after 7 days.\n")
        self.write("help/other.md", "# Other\n\nDrafts expire after 9 days.\n")
        self.cli("snapshot", self.config)
        self.by_hand("Exports are kept for 30 days.")
        self.read()
        self.cli("audit", self.config, code=None)
        recorded = ("guide.md", "Exports are kept for 30 days.", False)
        self.write("help/guide.md", "# Exports\n\nA long note about downloads stands here now, so that every later line begins much further down the page.\n\nExports are kept for 30 days.\n\nLinks expire after 7 days.\n")
        for command in ("watch", "extract", "watch"):
            self.cli(command, self.config, code=None)
            self.assertEqual([x for x in self.told() if "30 days" in x[1]], [recorded], command)
        self.write("help/guide.md", "# Exports\n\nLinks expire after 7 days.\n")
        self.write("help/other.md", "# Other\n\nDrafts expire after 9 days.\n\nExports are kept for 30 days.\n")
        self.cli("watch", self.config, code=None)
        first = [x for x in self.told() if "30 days" in x[1]]
        self.cli("watch", self.config, code=None)
        self.assertEqual([x for x in self.told() if "30 days" in x[1]], first)
        events = len(list(self.store().events()))
        self.cli("extract", self.config)
        self.assertEqual(len(list(self.store().events())), events, "nothing is written again")

    def test_a_person_who_linked_evidence_keeps_that_statement(self):
        self.write("help/guide.md", "# Exports\n\nExports are kept for 30 days.\n")
        self.read()
        claim = self.one("Exports are kept for 30 days")["claim"]
        self.cli("review", "link", self.config, claim, "--source", "policy", "--path", "rules.md", "--quote", "Basic exports are kept for 30 days.", "--reason", "Same period", "--actor", "sam")
        self.by_hand("Exports are kept for 30 days.")
        self.read()
        self.assertEqual([x["claim"] for x in self.rows(source="help") if x["evidence"]], [claim], "the link and its decision are not dropped")

    def test_what_cannot_be_read_is_a_gap(self):
        self.write("help/broken.md", "Text.\n\n{% include 'x' %}\n\n```\nnever closed\n")
        self.write("help/image.html", b"\x00\x01\x02binary")
        done = self.read(code=3)
        self.assertEqual({(x["subject"].split()[0], x["reason"]) for x in done["gaps"]}, {("broken.md", "unsupported"), ("broken.md", "malformed"), ("image.html", "unreadable")})


class RereadingTests(ExtractionCase):
    def events(self) -> int:
        return self.store().last_event()[0]

    def test_one_page_that_cannot_be_read_stops_no_other(self):
        self.write("help/deep.md", "".join("  " * n + "- a\n" for n in range(1000)))
        self.write("help/long.md", "A lamp is lent for " + "9" * 200_000 + " days.\n")
        self.cli("snapshot", self.config)
        found = self.result("extract", self.config, code=None)
        self.assertIn("the page is nested too deeply", str(found))
        began = time.perf_counter()
        self.cli("compare", self.config, code=None)
        self.assertLess(time.perf_counter() - began, 10)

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
        now = self.one("Basic keeps")
        self.assertEqual(now.pop("today")["text"], "Basic keeps exports for 60 days.")  # The preview read the page, and the record is still about the old words.
        self.assertEqual(now, old)  # A preview changes nothing.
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

    def test_a_removed_statement_that_returns_opens_its_finding_again(self):
        """KazProof read it itself, so it finds it itself."""
        page = GUIDE.replace("for 30 days", "for 60 days")
        gone = page.replace("Basic keeps exports for 60 days. ", "")
        finding = lambda: [(f.title, f.status) for f in self.store().heads("finding")]  # noqa: E731
        self.write("help/guide.md", page)
        self.read()
        self.bind("Basic keeps")
        self.cli("audit", self.config, code=None)
        self.assertEqual(finding(), [("Basic keeps exports for 60 days.", "open")])
        for command in ("audit", "watch"):
            with self.subTest(command):
                place = self.one("Basic keeps")["occurrence"]
                self.write("help/guide.md", gone)
                self.cli(command, self.config, code=None)
                self.cli("review", "remove", self.config, place, "--reason", "obsolete", "--actor", "sam")
                self.cli(command, self.config, code=None)
                self.assertEqual(finding(), [("Basic keeps exports for 60 days.", "awaiting_verification")])
                self.write("help/guide.md", page)
                self.cli(command, self.config, code=None)
                self.assertEqual((finding(), self.one("Basic keeps")["occurrence"]), ([("Basic keeps exports for 60 days.", "open")], place))

    def test_a_statement_of_a_file_of_claims_that_returns(self):
        page, said = GUIDE.replace("for 30 days", "for 60 days"), "Basic keeps exports for 60 days."
        claims = f'schema = 1\n[[claims]]\nid = "hand"\ntext = "{said}"\nquestion = "obligation"\nevidence = ["rule"]\n[[claims.occurrences]]\nid = "hand.1"\nsource = "help"\npath = "guide.md"\n'
        evidence = '[[selectors]]\nid = "rule"\nsource = "policy"\npath = "rules.md"\nquote = "Basic exports are kept for 30 days."\n'
        self.write("help/guide.md", page)
        self.write("claims.toml", claims + evidence)
        self.read()
        self.cli("claims", self.config, self.base / "claims.toml")
        self.cli("audit", self.config, code=None)
        state = lambda: ([f.status for f in self.store().heads("finding")], self.store().get("occ:hand.1").state, self.store().get("occ:hand.1").status)  # noqa: E731
        self.cli("review", "decide", self.config, "occ:hand.1", "--verdict", "contradicted", "--reason", "The policy says 30", "--actor", "kim", code=None)
        self.assertEqual(state(), (["open"], "current", "resolved"))
        self.write("help/guide.md", page.replace(said, ""))
        self.cli("watch", self.config, code=None)
        self.cli("review", "remove", self.config, "occ:hand.1", "--reason", "obsolete", "--actor", "sam")
        self.cli("watch", self.config, code=None)
        self.assertEqual(state(), (["awaiting_verification"], "removed", "missing"))
        self.write("help/guide.md", page)
        self.cli("watch", self.config, code=None)
        self.assertEqual(state(), (["open"], "current", "resolved"))
        self.write("claims.toml", claims.replace("hand", "other").replace(said, "Exports contain at most 5000 rows.") + evidence)  # Nobody has to look for it any more, which says nothing about the page.
        self.cli("claims", self.config, self.base / "claims.toml")
        self.write("help/guide.md", page + "\nWe answer fast.\n")
        self.cli("watch", self.config, code=None)
        self.assertEqual(state()[1], "removed")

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

        def failing(writer, *args, **more):
            if next(calls) == 4:
                raise KeyboardInterrupt
            return original(writer, *args, **more)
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


class RecordedTests(ExtractionCase):
    """Reading, recording by hand and editing in any order end like recording first and reading once."""

    SENTENCES = [f"{name} are kept for {n} days." for n, name in enumerate(("Exports", "Drafts", "Links", "Reports", "Archives", "Logs"), 3)]

    def history(self, seed: int, steps: int = 6) -> None:
        chance = random.Random(seed)
        self.config = self.write(f"history-{seed}.toml", self.base.joinpath("project.toml").read_text(encoding="utf-8").replace("schema = 1", f'schema = 1\nstate = "history-{seed}"'))
        self.cli("init", self.config)
        shutil.rmtree(self.base / "help")
        pages = {name: chance.sample(self.SENTENCES, 3) for name in ("guide.md", "other.md")}
        chosen: set[tuple[str, str]] = set()

        def write() -> None:
            for name, texts in pages.items():
                self.write(f"help/{name}", "# Page\n\n" + "\n\n".join(texts) + "\n")

        def record(*options: str) -> None:
            self.write("claims.toml", "schema = 1\n" + "".join(f'[[claims]]\nid = "hand-{n}"\ntext = "{t}"\n[[claims.occurrences]]\nsource = "help"\npath = "{p}"\n' for n, (p, t) in enumerate(sorted(chosen))))
            self.cli("claims", self.config, self.base / "claims.toml", *options, code=None)

        def told(*options: str) -> list[tuple[str, str, bool]]:
            rows = self.result("statements", self.config, *options)["statements"]
            return sorted((x["path"], x["text"], x["method"] == "extracted") for x in rows if x["source"] == "help" and x["status"] == "resolved")
        write()
        self.read()
        done = []
        for step in range(steps):
            name = chance.choice(sorted(pages))
            action = chance.choice(("insert", "drop", "shuffle", "record", "forget", "record"))
            if action == "insert" and (left := [s for s in self.SENTENCES if s not in pages[name]]):
                pages[name].insert(chance.randrange(len(pages[name]) + 1), chance.choice(left))
            elif action == "drop" and len(pages[name]) > 1 and (free := [s for s in pages[name] if (name, s) not in chosen]):
                pages[name].remove(chance.choice(free))
            elif action == "shuffle":
                chance.shuffle(pages[name])
            elif action == "record":
                chosen.add((name, chance.choice(pages[name])))
            elif action == "forget" and chosen:
                chosen.discard(chance.choice(sorted(chosen)))
            done.append((action, name))
            write()
            if action in ("record", "forget"):
                self.cli("snapshot", self.config)
                record()
            self.cli(chance.choice(("watch", "extract", "audit")) if step else "extract", self.config, code=None)
            self.read()
            state = ("--state-dir", str(self.base / f"fresh-{seed}-{step}"))
            self.cli("init", self.config, *state)
            self.cli("snapshot", self.config, *state)
            record(*state)
            self.cli("extract", self.config, *state)
            self.assertEqual(told(), told(*state), (seed, done))
            self.assertEqual({(p, t) for p, t, extracted in told() if not extracted}, chosen, (seed, done))

    def test_random_histories(self):
        for seed in range(4):
            self.history(seed)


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

    def test_a_sentence_of_a_policy_that_nobody_understands_is_open_everywhere(self):
        """It can be a duty that nobody noticed, so the audit, the list for people and the report have to name it."""
        self.write("policy/rules.md", "# Policy\n\nBasic exports are kept for 30 days.\n\nFast and simple.\n")
        self.write("help/guide.md", "Welcome!\n")
        self.read()
        self.assertEqual(self.result("audit", self.config, code=None)["state"]["unclassified"], 1)
        self.assertEqual([x["text"] for x in self.result("review", "list", self.config)["items"]], ["Fast and simple."])
        report = reported.reconcile(self, self.config)
        self.assertEqual([(x.kind, x.text) for x in report.open], [("unclassified", "Fast and simple.")])
        self.assertEqual({p.text: p.standing for p in report.places}["Fast and simple."], "governs")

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
