"""Documents that may not be read any more. Nothing that rests on them is shown, counted or used again, and everything comes back with the access."""
from __future__ import annotations

from collections import Counter
from contextlib import closing
from dataclasses import replace
import json
from operator import attrgetter
from pathlib import Path
import re
import sqlite3
import sys
import unittest
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests")]

from kazproof.app import listing, reader
from kazproof.domain import records as r
from kazproof.domain.errors import Conflict
from kazproof.observe import baseline
from kazproof.project import load_project
from kazproof.sources.manifest import Entry, Ignored, Manifest
from kazproof.storage import database
from kazproof.storage.store import Store
from kazproof.storage.withheld import Withheld
from support.project import rule_toml, source_toml
from test_connecting import ConnectedCase

SECRET = "# Nightjar plan\n\nNightjar records are kept for 90 days.\n\nNightjar lists can be shared with 8 people.\n\nRecords are kept for 30 days.\n"
CLAIMS = '''schema = 1
[[selectors]]
id = "days"
source = "product"
path = "limits.json"
key = "keep_days"
[[selectors]]
id = "ring"
source = "product"
path = "limits.json"
key = "ring_days"
{more}
[[claims]]
id = "retention"
text = "Records are kept for 30 days."
subject = "retention"
operator = "eq"
value = 30
unit = "day"
evidence = ["days"]
[[claims.occurrences]]
id = "keep"
source = "wiki"
path = "keep.md"
{secret}
'''
SECRET_CLAIMS = '''[[claims.occurrences]]
id = "inside"
source = "wiki"
path = "plans/nightjar.md"
[[claims]]
id = "ringing"
text = "Nightjar records are kept for 90 days."
subject = "nightjar retention"
operator = "eq"
value = 90
unit = "day"
evidence = ["ring"]
[[claims.occurrences]]
id = "ringing"
source = "wiki"
path = "plans/nightjar.md"
'''


class WithheldCase(ConnectedCase):
    def setUp(self):
        super().setUp()
        self.write("product/limits.json", '{"keep_days": 14, "share_people": 5, "ring_days": 21}')
        self.write("claims.toml", CLAIMS.format(more="", secret=SECRET_CLAIMS))
        self.world.put("s1", SECRET, path="plans/nightjar.md")

    def judge(self) -> dict:
        self.cli("audit", self.config, "--permissions", self.allowed, code=None)
        return self.result("next", self.config, "--limit", "10", code=None)

    def begin(self) -> None:
        """Everything that people and programs do with a workspace, also with the document that will be secret."""
        self.sync(code=0)
        self.cli("snapshot", self.config, "--source", "product")
        self.cli("extract", self.config, code=None)
        self.cli("claims", self.config, self.base / "claims.toml")
        self.judge()

    def hide(self, **behavior: object) -> dict:
        self.world.hide("s1")
        return self.sync(code=3, **behavior)

    def show(self) -> dict:
        self.world.show("s1")
        return self.sync(code=0)

    def hidden(self) -> set[str]:
        """IDs that cannot be seen at all."""
        store = self.store
        return set() if store.withheld is None else {row[0] for row in store.db.execute("SELECT DISTINCT w.id FROM temp.withheld w WHERE NOT EXISTS (SELECT 1 FROM head h WHERE h.id=w.id)")}


    def work(self) -> str:
        """People group, judge, correct and freeze, and all of it touches the document that will be secret. Returns the frozen state."""
        self.begin()
        pieces = {x["title"]: x["id"] for x in self.judge()["items"]}
        both, only = pieces["Records are kept for 30 days."], pieces["Nightjar records are kept for 90 days."]
        self.cli("group", "confirm", self.config, both, "--reason", "Nightjar and the help say the same", "--actor", "mona")
        self.cli("group", "confirm", self.config, only, "--reason", "Nightjar alone", "--actor", "mona")
        found = {f.title: f for f in self.store.heads("finding")}
        self.cli("review", "triage", self.config, found["Nightjar records are kept for 90 days."].id, "--severity", "High", "--reason", "Nightjar is grave", "--actor", "omar")
        self.cli("fix", "propose", self.config, both, "--actor", "mona", code=None)
        return self.result("baseline", "freeze", self.config, "--reason", "Before")["baseline"]["id"]

    def commands(self, baseline: str = "") -> dict[str, tuple]:
        """Every command that shows something of a workspace."""
        c = self.config
        frozen = {"verify": ("baseline", "verify", c, baseline), "compare": ("baseline", "compare", c, "--with", baseline), "baselines": ("baseline", "list", c),
                  "report of before": ("report", c, "--baseline", baseline), "report since": ("report", c, "--compared-with", baseline)}
        return {"runs": ("runs", c), "sources": ("sources", c), "statements": ("statements", c), "statements of wiki": ("statements", c, "--source", "wiki"), "inventory": ("inventory", c, "--no-snapshot"),
                "review": ("review", "list", c), "groups": ("group", "list", c), "fixes": ("fix", "list", c), "next": ("next", c, "--limit", "10"), "usage": ("assist", "usage", c), "impact": ("impact", c, "--no-snapshot"),
                "compared": ("compare", c, "--no-snapshot"), "translations": ("translations", c, "--no-snapshot"), "check": ("workspace", "check", c), "doctor": ("doctor", c),
                "product": ("uses", c, "product/limits.json"), "resume": ("resume", c), "snapshot": ("snapshot", c, "--permissions", self.allowed), "extract": ("extract", c), "audit": ("audit", c, "--no-snapshot"),
                "watch": ("watch", c, "--no-snapshot", "--full"), **(frozen if baseline else {}),
                "status": ("status", c), "status now": ("status", c, "--now"), "documents": ("documents", c), "every document": ("documents", c, *(x for s in listing.STATES for x in ("--state", s)))}

    def answers(self, baseline: str = "") -> dict[str, str]:
        """What every command says, for people and for programs."""
        found = {}
        store, c = self.store, self.config
        past = {"history": ("history", c, "--limit", "200"), **{f"change {n}": ("history", c, n) for n in range(1, store.last_event()[0] + 1)}, **{f"run {x.id}": ("runs", c, x.id) for x in store.runs()}}
        for name, words in {**self.commands(baseline), "search": ("review", "search", c, "--state", "all", "--limit", "200"), "state": ("workspace", "status", c), **past}.items():
            for form in ((), ("--json",)):
                found[" ".join((name, *form))] = self.cli(*words, *form, code=(0, 1, 2, 3)) + self.stderr
        for kind in ("claim", "occurrence", "finding", "cause", "decision", "remediation"):
            for record in store.heads(kind):
                if kind == "remediation":
                    found[f"show {record.id}"] = self.cli("fix", "show", self.config, record.id, code=None)
                elif kind == "cause":
                    found[f"group {record.id}"] = self.cli("group", "show", self.config, record.id, "--json", code=None)
                else:
                    found[f"explain {record.id}"] = self.cli("explain", self.config, record.id, "--json", code=None)
                    found[f"piece {record.id}"] = self.cli("review", "show", self.config, record.id, "--json", code=(0, 2, 3)) + self.stderr
        return found

    def files(self, name: str, *args: object) -> dict[str, bytes]:
        """A report in every format that needs no font."""
        folder = self.outside / name
        self.cli("report", self.config, "--output", folder, *(x for f in ("html", "markdown", "xlsx", "json", "jsonl", "csv", "sarif") for x in ("--format", f)), *args, code=None)
        found = {}
        for path in sorted(folder.rglob("*")):
            if path.suffix == ".xlsx":
                with zipfile.ZipFile(path) as book:
                    found.update({f"{path.name} {x}": book.read(x) for x in book.namelist()})
            elif path.is_file():
                found[path.name] = path.read_bytes()
        return found


def telling(text: str | bytes) -> bool:
    """Whether it says anything of the document. Its name, its words and what people wrote about it all have this word."""
    return b"nightjar" in (text.encode() if isinstance(text, str) else text).lower()


class LeakTests(WithheldCase):
    def quiet(self, said: dict, gone: set[str]) -> None:
        for name, text in said.items():
            with self.subTest(name):
                self.assertFalse(telling(text), text)
                data = text.encode() if isinstance(text, str) else text
                self.assertEqual([x for x in gone if x.encode() in data], [])

    def test_nothing_of_it_is_shown_anywhere(self):
        baseline = self.work()
        before = self.answers(baseline)
        self.assertLessEqual({f"{x} --json" for x in ("statements", "groups", "fixes", "next", "report of before", "report since")}, {k for k, v in before.items() if telling(v)})
        self.assertLessEqual({"report.en.html", "report.en.md", "brief.en.html", "report.json", "report.jsonl", "report.sarif", "findings.csv", "statements.csv", "report.en.xlsx xl/worksheets/sheet3.xml"},
                             {k for k, v in self.files("open").items() if telling(v)})
        ids = {k.partition(" ")[2] for k in before if k.startswith(("explain ", "show "))}
        self.hide()
        gone = self.hidden()
        self.assertEqual({x.partition(":")[0] for x in gone}, {"binding", "cause", "claim", "comparison", "coverage", "decision", "evidence", "finding", "fix", "occ", "selector"})
        self.quiet(self.answers(baseline), gone)
        self.judge()
        self.quiet(self.answers(baseline), gone)
        self.quiet(self.files("now"), gone)
        self.quiet(self.files("old", "--baseline", baseline), gone)
        for ident in sorted(ids & gone):
            word = ident.partition(":")[0]
            said = [(self.cli("explain", self.config, x, code=2), self.stderr.replace(x, "ID")) for x in (ident, f"{word}:{'0' * 24}")]
            self.assertEqual(said[0], said[1])  # It is as unknown as one that never was.
        self.assertGreater(len(ids & gone), 8)

    def test_a_change_does_not_tell_how_much_is_hidden(self):
        self.work()
        whole = [self.result("history", self.config, n) for n in range(1, self.store.last_event()[0] + 1)]
        self.assertEqual({x["more"] for x in whole}, {0})
        self.hide()
        told = [self.result("history", self.config, n) for n in range(1, len(whole) + 1)]
        self.assertEqual([(x["change"]["records"], x["more"]) for x in told], [(len(x["records"]), 0) for x in told])
        self.assertLess(sum(len(x["records"]) for x in told), sum(len(x["records"]) for x in whole))
        self.assertEqual([x["records"] for x in self.result("history", self.config, "--limit", "200")["changes"]][-len(told):], [len(x["records"]) for x in reversed(told)])
        self.show()
        self.assertEqual([self.result("history", self.config, n) for n in range(1, len(whole) + 1)], whole)

    def test_it_looks_as_if_it_had_never_been_there(self):
        """The same work without the document, compared with this workspace after the withdrawal."""
        self.work()
        self.hide()
        self.judge()
        twin = WithheldCase()
        twin.setUp()
        self.addCleanup(twin.doCleanups)
        twin.world.documents.pop("s1")
        twin.world.log.pop()
        twin.world.events.pop()
        twin.write("claims.toml", CLAIMS.format(more="", secret=""))
        twin.begin()
        twin.judge()

        def plain(case: WithheldCase, words: tuple) -> list[str]:
            text = case.cli(*words, "--json", code=(0, 1, 2, 3)) or case.stderr
            if text.startswith("{"):
                found = json.loads(text)
                text = json.dumps(found.get("result", found), indent=1, sort_keys=True, ensure_ascii=False)
            text = text.replace(json.dumps(str(case.config))[1:-1], "project.toml")  # The two stand in different folders.
            text = re.sub(r'"(run|snapshot):[0-9a-f]+"|"\d{4}-\d\d-\d\dT[\d:]+Z"|"[0-9a-f]{64}"', '"X"', text)
            return [x.strip(" ,") for x in text.splitlines()]
        mine, other = self.commands(), twin.commands()
        for name in sorted(set(mine) - {"runs", "check"}):
            with self.subTest(name):
                added = Counter(plain(self, mine[name])) - Counter(plain(twin, other[name]))
                gap = {'"detail": "some documents may not be read, and nothing that rests on them is shown"', '"reason": "withheld"', '"source": "wiki"', '"subject": "wiki"', '"completeness": "partial"', '"gaps": 1', '"gaps": ['}
                self.assertEqual({x for x in added if x not in "[]{}" and x not in gap} - {'"triaged": 1', '"status": "triaged"', '"decide": 0', '"correct": 1', '"next": "correct"', '"judged": "person"', '"who": "person"', '"doubted": 0', '"doubted": false', '"contradiction": 0', '"total": 1', '"begin": null'}, set())  # People had already looked at one finding, so it waits for its correction and no longer for a decision, also not for that of the AI, and nobody is told to begin with it.
        counts = [json.loads(x.cli("workspace", "check", x.config, "--json"))["result"]["records"] for x in (self, twin)]
        self.assertEqual(*({k: v for k, v in x.items() if k not in ("selector", "snapshot", "baseline")} for x in counts))

    def test_requests_to_a_model_do_not_name_it(self):
        self.begin()
        shown, secret = "occ:keep", "occ:ringing"
        with Store.open(load_project(self.config).state) as store:
            run = store.start_run("assist", "a" * 64, owner="test")
            blob = store.blobs.put(b"{}")
            with store.change("assist", actor="test") as change:
                change.put(r.Usage(id="usage:one", rev=1, project="sample-help", run=run.id, ordinal=1, provider="p", model="m", purpose="judge", status="sent", request=blob, permission="b" * 64,
                                   retention="none", started_at="2027-07-01T00:00:00Z", items=(shown, secret, "another text")))
            run.finish("completed", {})
        self.assertEqual(self.store.get("usage:one").items, (shown, secret, "another text"))
        self.hide()
        self.assertEqual(self.store.get("usage:one").items, (shown, "another text"))
        with Store.open(load_project(self.config).state) as store, store.change("assist", actor="test") as change:
            change.save(replace(store.get("usage:one"), status="failed", finished_at="2027-07-01T00:00:01Z"))
        self.assertEqual(self.store.get("usage:one").items, (shown, "another text"))
        self.show()
        self.assertEqual((self.store.get("usage:one").items, self.store.get("usage:one").status), ((shown, secret, "another text"), "failed"))


class ReturnTests(WithheldCase):
    def newest(self) -> dict[str, r.Record]:
        store = self.store
        return {x.id: x for kind in store.kinds() if kind not in ("snapshot", "baseline") for x in store.heads(kind)}

    def test_everything_comes_back_with_the_access(self):
        self.work()
        before = self.newest()
        self.hide()
        self.assertLess(len(self.newest()), len(before) - 15)
        self.show()
        self.assertEqual(self.newest(), before)
        self.judge()
        after = self.newest()
        self.assertEqual({k: (v.kind, getattr(v, "status", "")) for k, v in after.items()}, {k: (v.kind, getattr(v, "status", "")) for k, v in before.items()})
        self.assertEqual(self.store.problems(), [])

    def test_what_happened_in_between_is_kept(self):
        baseline = self.work()
        self.hide()
        self.assertEqual([(f.title, f.status, f.cause) for f in self.store.heads("finding")], [("Records are kept for 30 days.", "triaged", None)])
        [piece] = self.judge()["items"]
        self.cli("group", "confirm", self.config, piece["id"], "--reason", "The help is old", "--actor", "mona")
        self.cli("fix", "propose", self.config, piece["id"], "--actor", "mona", code=None)
        self.assertEqual([(f.status, f.cause) for f in self.store.heads("finding")], [("proposed", piece["id"])])
        self.show()
        self.judge()
        self.assertEqual(len(list(self.store.heads("remediation"))), 2)
        causes = {c.id: len(c.members) for c in self.store.heads("cause")}
        self.assertEqual((causes[piece["id"]], sorted(causes.values())), (1, [1, 1, 2]))
        self.assertEqual(self.result("baseline", "verify", self.config, baseline)["problems"], [])
        self.assertEqual(self.store.problems(), [])

    def test_claims_that_are_recorded_again(self):
        """A file with claims about the document still lies in the project. Recording it writes nothing new, and nothing of it shows."""
        self.begin()
        self.hide()
        revisions = lambda: self.store.db.execute("SELECT count(*) FROM main.revision WHERE id NOT LIKE 'snapshot:%'").fetchone()[0]  # noqa: E731
        self.cli("claims", self.config, self.base / "claims.toml", code=None)
        self.judge()
        first = revisions()
        for _ in range(2):
            self.cli("claims", self.config, self.base / "claims.toml", code=None)
            self.judge()
        self.assertEqual(revisions(), first)
        self.assertFalse(telling(self.cli("next", self.config, "--json", code=None)))
        self.show()
        self.judge()
        self.assertEqual(self.store.problems(), [])
        self.assertEqual({f.title for f in self.store.heads("finding")}, {"Records are kept for 30 days.", "Nightjar records are kept for 90 days."})


class ReachTests(WithheldCase):
    """How a document is withdrawn, and what then rests on it."""

    def test_a_document_that_was_deleted_later_stays_withheld(self):
        self.begin()
        self.hide()
        self.world.delete("s1")
        found = self.sync(code=0)
        self.assertEqual((found["completeness"], telling(self.cli("statements", self.config, "--json"))), ("complete", False))
        self.judge()
        self.assertFalse(telling(self.cli("next", self.config, "--json", code=None)))

    def test_one_that_was_only_deleted_is_no_secret(self):
        self.begin()
        self.world.delete("s1")
        self.sync(code=0)
        self.assertTrue(telling(self.cli("statements", self.config, "--json")))
        self.assertEqual(self.hidden(), set())

    def test_a_whole_area(self):
        self.begin()
        self.world.denied = {"help"}
        self.assertEqual(self.sync(code=3)["artifacts"], 0)
        self.assertEqual([x for x in self.store.heads("occurrence") if x.source == "source:wiki"], [])
        self.assertNotIn("Records are kept", self.cli("statements", self.config, "--json", code=None))
        self.world.denied = set()
        self.sync(code=0)
        self.assertEqual(self.hidden(), set())
        self.assertTrue(telling(self.cli("statements", self.config, "--json")))

    def test_former_places_are_withheld_as_well(self):
        self.begin()
        self.world.put("s1", path="plans/other.md")
        self.sync(code=0)
        self.cli("extract", self.config, code=None)
        self.judge()
        self.hide()
        self.assertEqual({x.path for x in self.store.heads("occurrence")}, {"keep.md", "share.md"})
        self.assertFalse(telling(self.cli("statements", self.config, "--json")))
        self.world.put("n1", "# New\n\nA new page.\n", path="plans/nightjar.md")
        gaps = [(g["subject"], g["reason"]) for g in self.sync(code=3)["gaps"]]
        self.assertEqual(gaps, [("plans/nightjar.md", "unavailable"), ("wiki", "withheld")])  # What was said about this place belongs to the other one.
        self.assertNotIn("A new page", json.dumps(self.texts()))

    def test_what_was_counted_or_searched_in_the_whole_source(self):
        """That something is nowhere, or how many pages there are, was true with the document. Now it has to be found out again."""
        self.write("claims.toml", CLAIMS.format(secret="", more="""[[selectors]]
id = "nowhere"
source = "wiki"
path = "**"
key = "quote:tapes"
form = "absence"
[[claims]]
id = "tapes"
text = "The help never mentions tapes."
subject = "tapes"
operator = "absent"
evidence = ["nowhere"]
[[claims.occurrences]]
id = "share"
source = "wiki"
path = "share.md"
quote = "A list can be shared with 5 people."
"""))
        self.begin()
        proof = lambda: [e for e in self.store.heads("evidence") if e.selector.startswith("selector:nowhere")]  # noqa: E731
        self.assertEqual(len(proof()), 1)
        self.hide()
        self.assertEqual(proof(), [])
        self.judge()
        self.assertEqual(len(proof()), 1)
        self.assertGreater(proof()[0].rev, 1)

    def test_what_was_found_out_about_names_of_the_product(self):
        """That a setting is described somewhere tells something about the page that describes it."""
        self.config.write_text(self.config.read_text(encoding="utf-8") + '\n[[registries]]\nid = "settings"\nsource = "product"\npath = "limits.json"\n', encoding="utf-8")
        self.world.put("s1", SECRET + "\nSet `ring_days` to change it.\n")
        self.begin()
        described = lambda: {x.path: x for x in self.store.heads("coverage") if x.method == "inventory"}  # noqa: E731
        self.cli("inventory", self.config, "--permissions", self.allowed, code=None)
        self.assertIn("documented", str(described()))
        self.hide()
        self.assertEqual(described(), {})
        self.cli("inventory", self.config, "--permissions", self.allowed, code=None)
        self.assertTrue(described())
        self.assertNotIn("nightjar", str(described()))

    def test_what_waits_for_a_person_and_what_a_person_said(self):
        praised = SECRET + "\nNightjar is better than any other list.\n"
        self.world.put("s1", praised)
        self.begin()
        praise = next(x for x in self.store.heads("claim") if "better than" in x.text)
        for kind in ("narrative", "checkable"):
            self.cli("review", "classify", self.config, praise.id, "--as", kind, "--reason", "Nightjar only", "--actor", "mona")
        self.world.put("s1", praised.replace("Nightjar records are kept for 90 days.", ""))
        self.sync(code=0)
        self.judge()  # Somebody has to say what became of the sentence.
        waiting = lambda: list(self.store.heads("packet"))  # noqa: E731
        self.assertTrue(waiting())
        with Store.open(load_project(self.config).state) as store, store.change("review", actor="test") as change:
            last = change.save(replace(store.get(praise.id), order=7))  # A revision that no place names yet.
        self.assertGreater(last.rev, praise.rev + 2)
        self.hide()
        self.assertEqual(waiting(), [])
        self.assertIsNone(self.store.find(praise.id))
        self.assertEqual([x for x in range(1, last.rev + 1) if self.store.find(f"{praise.id}@{x}")], [])

    def test_former_captures_name_nothing_in_any_part(self):
        found = Withheld({"source:wiki": frozenset({"plans/a.md", "plans/b.bin", "plans/c.pdf"})}, {"source:wiki": 1}, 0, "x")
        entry = lambda path: Entry(path=path, status="unreadable", detail="broken")  # noqa: E731
        whole = Manifest(source="wiki", adapter="feed", adapter_version="1", revision="content:0", policy={}, entries=(entry("keep.md"), entry("plans/a.md")),
                         ignored=(Ignored("other.bin", "*.bin"), Ignored("plans/b.bin", "*.bin")), gaps=(r.Gap("keep.md", "unreadable", "broken"), r.Gap("plans/c.pdf", "unreadable", "broken")))
        left = found.without(whole, "source:wiki")
        self.assertNotIn("plans", str(left))
        self.assertEqual(([x.path for x in left.entries], [x.path for x in left.ignored], [(g.subject, g.reason) for g in left.gaps]), (["keep.md"], ["other.bin"], [("keep.md", "unreadable"), ("wiki", "withheld")]))
        self.assertEqual(replace(found.without(whole, "source:other"), gaps=whole.gaps), whole)

    def test_an_evaluation_that_began_before(self):
        """Another process withdraws the document while this one is at work."""
        self.begin()
        with Store.open(load_project(self.config).state) as store:
            claim = store.get("claim:ringing")
            self.hide()
            with self.assertRaisesRegex(Conflict, "may not be read any more since this began"), store.change("audit", actor="test") as change:
                change.save(replace(claim, text="Nightjar records are kept for 91 days."))
            store.look_again()
            self.assertIsNone(store.find("claim:ringing"))
        self.assertEqual(self.store.problems(), [])


class ComparisonTests(WithheldCase):
    """A policy, a page that contradicts it, and a document of the wiki that repeats a part of the policy and is withdrawn later."""

    TERMS = ("Customers can return a parcel within 30 days.", "A lost parcel is refunded within 10 days.", "A damaged parcel is refunded within 20 days.")

    def setUp(self):
        super().setUp()
        self.write("policy/terms.md", "# Terms\n\n" + "\n\n".join(self.TERMS) + "\n")
        self.write("help/page.md", "# Parcels\n\nCustomers can return a parcel within 14 days.\n\n- A parcel weighs at most 20 kilograms.\n")
        self.world.put("s1", "# Nightjar\n\n" + "\n\n".join(self.TERMS[:2]) + "\n\nA parcel weighs at most 20 kilograms.\n", path="plans/nightjar.md")
        text = self.config.read_text(encoding="utf-8")
        self.config.write_text(text + "\n" + source_toml("policy", role="obligation", extra='approval = "approved"') + source_toml("help")
                               + rule_toml("terms", "obligation", "all", ["policy"], ["help", "wiki"], True), encoding="utf-8")
        self.sync(code=0)
        for command in ("snapshot", "extract", "compare", "audit"):
            self.cli(command, self.config, "--permissions", self.allowed, code=None) if command == "snapshot" else self.cli(command, self.config, code=None)

    def relations(self, *command: object) -> set[tuple[str, str]]:
        found = self.result(*(command or ("compare", self.config)), code=None)
        return {(x["relation"], (x["other"] or x["governing"])["text"]) for x in found["comparisons"]}

    def test_comparing_goes_on_after_a_withdrawal(self):
        self.hide()
        self.write("help/page.md", "# Parcels\n\nCustomers can return a parcel within 14 days.\n\nA lost parcel is refunded within 99 days.\n")
        said = self.cli("watch", self.config, "--permissions", self.allowed, code=None)
        self.assertIn("A lost parcel is refunded within 99 days.", said)
        waiting = [x for x in self.result("next", self.config, "--limit", "10", code=None)["items"] if x["kind"] == "comparison"]
        self.assertEqual(len([x for x in waiting if "99 days" in json.dumps(x) or "14 days" in json.dumps(x)]), 2)

    def test_the_name_of_a_page_that_lacks_a_statement(self):
        self.assertIn("nightjar", "".join(self.answers().values()), "the control names it")
        self.hide()
        self.cli("watch", self.config, "--permissions", self.allowed, code=None)
        for command, text in self.answers().items():
            with self.subTest(command):
                self.assertNotIn("nightjar", text.casefold())

    def test_the_few_fields_of_a_list_are_those_of_the_record(self):
        """Lists take them from the database. A record that names a hidden one tells nobody that name, there as well."""
        with Store.open(self.config.parent / ".kazproof") as store, store.change("test", actor="test") as change:
            hidden = next(o for o in store.heads("occurrence") if o.path == "plans/nightjar.md")
            shown = next(o for o in store.heads("occurrence") if o.path == "page.md")
            change.save(replace(shown, copy_of=hidden.id))
        for named in (hidden.id, None):
            store, found = self.store, 0
            for kind, names in reader.BIG.items():
                light = {x.id: x for x in reader.Quick(store).heads(kind)}
                self.assertEqual([*light], store.ids(kind))
                for record in store.heads(kind):
                    self.assertEqual({n: attrgetter(n)(light[record.id]) for n in names}, {n: attrgetter(n)(record) for n in names})
                    found += 1
            self.assertGreater(found, 10)
            self.assertEqual(reader.Quick(store).get(shown.id).copy_of, named)
            if named:
                self.hide()

    def test_nothing_was_compared_since_the_withdrawal(self):
        """What was stored before must be right by itself. A page that is open is still named, and the hidden one is not."""
        named = lambda: {x.page.partition(" ")[2] for x in self.store.heads("comparison") if x.page}  # noqa: E731
        self.write("help/page.md", "# Parcels\n\nCustomers can return a parcel within 30 days.\n\nA lost parcel is refunded within 10 days.\n\n- A parcel weighs at most 20 kilograms.\n")
        self.cli("watch", self.config, "--permissions", self.allowed, code=None)
        self.assertEqual(named(), {"page.md", "plans/nightjar.md"}, "the control knows both")
        self.world.hide("s1")
        self.sync(code=3)
        self.assertEqual(named(), {"page.md"})

    def test_the_other_form_of_an_open_sentence_before_anything_is_read_again(self):
        sentence, weight = "A parcel weighs at most 20 kilograms.", lambda store: [(x.text, x.rev) for x in store.heads("claim") if "20 kilograms" in x.text]
        self.hide()
        self.cli("watch", self.config, "--permissions", self.allowed, code=None)
        [(_, rev)] = weight(self.store)
        self.world.put("s2", f"# Parcels\n\n{sentence}\n", path="plans/later.md")
        self.sync(code=3)
        self.cli("watch", self.config, "--permissions", self.allowed, code=None)
        self.assertGreater(max(n for _, n in weight(self.store)), rev, "the hidden page wrote the newest revision")
        frozen = self.result("baseline", "freeze", self.config, code=None)["baseline"]["id"]
        self.world.hide("s2")
        self.sync(code=3)
        store = self.store
        self.assertEqual(weight(store), [(sentence, rev)])
        with baseline.reopen(store, baseline.open_manifest(store, store.get(frozen).manifest)) as past:
            self.assertEqual(weight(past), [(sentence, rev)])
        self.cli("audit", self.config, "--no-snapshot", code=None)
        for words in (("report", self.config), ("report", self.config, "--baseline", frozen), ("statements", self.config), ("baseline", "verify", self.config, frozen)):
            self.cli(*words, code=(0, 1, 3))

    def test_the_other_form_of_an_open_sentence(self):
        self.hide()
        self.cli("watch", self.config, "--permissions", self.allowed, code=None)
        texts = [x["text"] for x in self.result("statements", self.config, code=None)["statements"]]
        self.assertEqual(texts.count("A parcel weighs at most 20 kilograms."), 1)
        self.cli("baseline", "freeze", self.config)
        self.assertEqual(self.result("workspace", "check", self.config)["problems"], [])
        self.show()
        self.cli("watch", self.config, "--permissions", self.allowed, code=None)
        texts = [x["text"] for x in self.result("statements", self.config, code=None)["statements"]]
        self.assertEqual(texts.count("A parcel weighs at most 20 kilograms."), 2)


class StateTests(WithheldCase):
    def test_a_frozen_state_is_still_proven(self):
        baseline = self.work()
        whole = self.result("baseline", "verify", self.config, baseline)
        self.hide()
        found = self.run_json("baseline", "verify", self.config, baseline, code=3)
        self.assertEqual((found["result"]["verified"], found["result"]["problems"], found["completeness"], found["result"]["baseline"]["withheld"]), (True, [], "partial", True))
        self.assertNotIn("open_findings", found["result"]["baseline"])
        self.assertIn("open_findings", whole["baseline"])
        self.cli("baseline", "promote", self.config, baseline, "--label", "provisional", "--reason", "x", "--approver", "sara", code=2)
        self.assertIn("nobody can answer for all of it", self.stderr)

    def test_damage_in_a_hidden_part_is_found_and_not_named(self):
        baseline = self.work()
        self.hide()
        with closing(sqlite3.connect(load_project(self.config).state / database.FILE)) as db:
            [secret] = {row[0] for row in db.execute("SELECT id FROM revision WHERE id LIKE 'finding:%' AND body LIKE '%Nightjar%'")}
        with closing(sqlite3.connect(load_project(self.config).state / database.FILE)) as db, db:
            db.execute("DROP TRIGGER revision_update")
            db.execute("UPDATE revision SET body=replace(body, 'Nightjar', 'Nightowl') WHERE id=?", (secret,))
        found = self.cli("baseline", "verify", self.config, baseline, code=None)
        self.assertIn("a record that may not be shown any more was modified", found)
        self.assertNotIn(secret, found)
        checked = self.cli("workspace", "check", self.config, code=1)
        self.assertIn("a record that may not be shown any more is damaged", checked)
        self.assertNotIn(secret, checked)

    def test_an_export_is_refused_and_a_backup_keeps_the_withdrawal(self):
        self.work()
        self.cli("export", self.config, self.outside / "open.zip")
        self.hide()
        self.cli("export", self.config, self.outside / "all.zip", code=2)
        self.assertIn("some documents may not be read any more", self.stderr)
        self.assertFalse((self.outside / "all.zip").exists())
        self.cli("workspace", "backup", self.config, self.outside / "backup")
        elsewhere = ("--state-dir", self.outside / "restored")
        self.cli("workspace", "restore", self.config, self.outside / "backup", *elsewhere)
        said = self.cli("statements", self.config, "--json", *elsewhere)
        self.assertEqual((telling(said), "Records are kept" in said), (False, True))

    def test_derived_tables_stay_complete(self):
        self.work()
        self.hide()
        tables = lambda db: [sorted(db.execute(f"SELECT * FROM {x}"), key=repr) for x in ("head", "reference", "lookup")]  # noqa: E731
        with closing(sqlite3.connect(load_project(self.config).state / database.FILE)) as db:
            before = tables(db)
        with Store.open(load_project(self.config).state) as store:
            store.rebuild()
        with closing(sqlite3.connect(load_project(self.config).state / database.FILE)) as db:
            self.assertEqual(tables(db), before)
        self.assertEqual(self.store.problems(), [])

    def test_nothing_is_hidden_without_a_withdrawal(self):
        self.begin()
        self.assertIsNone(self.store.withheld)
        self.assertEqual(self.store.db.execute("SELECT name FROM temp.sqlite_master").fetchall(), [])


if __name__ == "__main__":
    unittest.main()
