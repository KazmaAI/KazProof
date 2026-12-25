"""A check that is repeated only does what something changed since. What it leaves out is counted here, and that it leaves out nothing that could have another answer."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from contextlib import closing, contextmanager
from dataclasses import replace
from pathlib import Path
import shutil
import sqlite3
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests")]

from kazproof.app import auditing, comparing, extracting, grouping, listing, observing, overview, reader, reporting, reviewing, searching, upcoming
from kazproof.app.waiting import stoppable, telling
from kazproof.domain import records as r
from kazproof.domain.errors import Cancelled, IntegrityError
from kazproof.evidence import unchanged
from kazproof.evidence.translation import Translated
from kazproof.project import load_project
from kazproof.report.arabic import sentence
from kazproof.storage.store import Store
from support.project import ProjectCase, rule_toml, source_toml
from support.site import page

RULE = "# Rules\n\nReturns are possible within 14 days.\n\nInvoices are kept for 7 years.\n"
REGEL = "# القواعد\n\nيمكن الإرجاع خلال 14 يومًا.\n\nتُحفظ الفواتير لمدة 7 سنوات.\n"
EN = "# Returns {n}\n\nReturns are possible within 14 days.\n\nThe shop in hall {n} opens at 09:30.\n"
AR = "# الإرجاع {n}\n\nيمكن الإرجاع خلال 14 يومًا.\n\nيفتح المتجر في القاعة {n} الساعة 09:30.\n"
PAIRS = '\n[[translations]]\nid = "help"\nsource = "docs"\npages = [{ from = "en/{page}.md", to = "ar/{page}.md" }]\n'
PAGES = 3


class AgainCase(ProjectCase):
    def setUp(self):
        super().setUp()
        self.write("rules/rules.md", RULE)
        for n in range(PAGES):
            self.write(f"docs/en/p{n}.md", EN.format(n=n))
            self.write(f"docs/ar/p{n}.md", AR.format(n=n))
        self.describe()
        self.cli("init", self.config)

    def describe(self, more: str = "", pairs: str = PAIRS) -> None:
        self.configure(source_toml("rules", role="obligation", extra='approval = "approved"'), source_toml("docs", extra='locales = { ar = ["ar/**"] }'),
                       rules=rule_toml("rules", "obligation", "all", ["rules"], ["docs"], True) + pairs + more)

    @contextmanager
    def counted(self):
        """How often a pair of pages was compared, statements were compared with each other, and a page was read."""
        found = {"pairs": [], "statements": 0, "pages": []}
        check, match, write = Translated.check, comparing.match, extracting.PageWriter.write

        def checked(this, kind, path):
            found["pairs"].append(path)
            return check(this, kind, path)

        def matched(*args):
            found["statements"] += 1
            return match(*args)

        def written(this, *args, **more):
            found["pages"].append(this.path)
            return write(this, *args, **more)
        with patch.object(Translated, "check", checked), patch.object(comparing, "match", matched), patch.object(extracting.PageWriter, "write", written):
            yield found

    def audit(self, *args) -> dict:
        with self.counted() as found:
            self.told = self.result("audit", self.config, *args, code=None)
        return found

    def ready(self) -> None:
        self.cli("compare", self.config, code=None)
        self.audit()

    def stored(self) -> list[tuple]:
        """Every record of the workspace, without its time."""
        with Store.open(load_project(self.config).state) as store:
            return [(k, i, v, d) for k in ("claim", "occurrence", "comparison", "evidence", "binding", "selector") for i, v, d in store.digests(k)]


NOTHING = {"pairs": [], "statements": 0, "pages": []}


class NothingChangedTests(AgainCase):
    def test_a_second_check_compares_nothing_and_reads_nothing(self):
        self.ready()
        before, told = self.stored(), self.told
        for _ in range(2):
            self.assertEqual(self.audit(), NOTHING)
            self.assertEqual((self.stored(), self.told), (before, told))
        self.assertTrue(all(any(x[0] == kind for x in before) for kind in ("evidence", "comparison")))

    def test_the_first_check_after_a_comparison_only_compares_the_pairs(self):
        """What the program writes down about pairs of pages is no statement of a document."""
        self.cli("compare", self.config, code=None)
        self.assertEqual(self.audit(), {**NOTHING, "pairs": [f"ar/p{n}.md" for n in range(PAGES)]})

    def test_sentences_of_the_program_are_compared_with_nothing(self):
        """Its sentence about a pair of pages names both files, and numbers in their names are no values."""
        self.cli("compare", self.config, code=None)
        relations = [x for kind in comparing.WORK for x in ("--relation", kind)]
        first = self.result("compare", self.config, *relations, code=None)
        self.audit()
        self.write("docs/en/p0.md", EN.format(n=0) + "\nParking is free.\n")  # So that it has to compare again.
        self.audit()
        self.write("docs/en/p0.md", EN.format(n=0))
        self.audit()
        found = self.result("compare", self.config, *relations, code=None)
        self.assertEqual({x["comparison"] for x in found["comparisons"]}, {x["comparison"] for x in first["comparisons"]})
        self.assertNotIn("says the same in", self.cli("compare", self.config, *relations, "--json", code=None))

    def test_an_answer_that_changes_no_statement(self):
        """Somebody confirms an agreement and sets a difference aside. Nothing is compared again, and a whole comparison would find the same."""
        self.write("docs/en/p2.md", EN.format(n=2).replace("14", "21"))
        self.ready()
        every = self.result("compare", self.config, *(x for k in ("same", "agrees", "conflict") for x in ("--relation", k)), code=None)["comparisons"]
        yes, no = (next(x["comparison"] for x in every if (x["relation"] == "conflict") is wrong) for wrong in (False, True))
        for name, ident in (("accept", yes), ("dismiss", no)):
            self.cli("review", name, self.config, ident, "--reason", name, "--actor", "rana")
        self.assertEqual(self.audit(), NOTHING)
        before = self.stored()
        self.assertEqual([self.answers()[i] for i in (yes, no)], [("accepted", "rana", "accept"), ("dismissed", "rana", "dismiss")])
        with patch.object(comparing, "VERSION", "other"):
            self.assertGreater(self.audit()["statements"], 0)
        self.assertEqual(self.stored(), before)

    def answers(self) -> dict[str, tuple]:
        with Store.open(load_project(self.config).state) as store:
            return {c.id: (c.status, c.actor, c.reason) for c in store.heads("comparison")}

    def test_an_answer_counts_for_an_equal_pair(self):
        """The same words of two documents that decide, with one of them answered. The other one gets that answer also if nothing is compared again."""
        self.ready()
        with Store.open(load_project(self.config).state) as store:
            one = next(c for c in store.heads("comparison") if c.relation in comparing.AGREES)
            with store.change("compare", actor="test") as change:
                change.save(replace(one, id="comparison:twin"))
                change.save(replace(one, id="comparison:stranger", rule="another"))
        self.cli("review", "accept", self.config, "comparison:twin", "--reason", "the same", "--actor", "rana")
        with Store.open(load_project(self.config).state) as store, store.change("compare", actor="test") as change:
            change.save(replace(store.get(one.id), status="open", actor=None, reason=""))
        self.assertEqual(self.audit(), NOTHING)
        self.assertEqual([self.answers()[i] for i in ("comparison:twin", one.id, "comparison:stranger")], [("accepted", "rana", "the same")] * 2 + [("open", None, "")])


class ChangedTests(AgainCase):
    """Near cases in which the answer can be another one."""

    def setUp(self):
        super().setUp()
        self.ready()

    def test_a_changed_page(self):
        self.write("docs/ar/p1.md", AR.format(n=1).replace("14", "30"))
        found = self.audit()
        self.assertEqual((found["pairs"], found["pages"]), (["ar/p1.md"], ["ar/p1.md"]))
        self.assertGreater(found["statements"], 0)
        self.assertEqual(self.told["state"]["versions"], {"contradicted": 1, "supported": PAGES - 1})
        self.assertEqual(self.audit(), NOTHING)

    def test_a_page_that_changed_and_came_back_has_another_history(self):
        """Its text is the one of the last check, but it was changed later than its original now."""
        self.write("docs/en/p1.md", EN.format(n=1).replace("14", "30"))
        self.cli("snapshot", self.config)
        self.write("docs/en/p1.md", EN.format(n=1))
        self.assertEqual(self.audit()["pairs"], ["ar/p1.md"])

    def test_a_new_and_a_missing_page(self):
        self.write("docs/en/p9.md", EN.format(n=1))
        self.assertEqual(len(self.audit()["pairs"]), PAGES + 1)
        (self.base / "docs/ar/p0.md").unlink()
        self.assertIn("ar/p0.md", self.audit()["pairs"])
        self.assertEqual(self.told["state"]["versions"], {"contradicted": 2, "supported": PAGES - 1})

    def test_a_file_that_a_link_leads_to(self):
        self.write("docs/en/p0.md", EN.format(n=0) + "\nRead [the plan](../plan.txt).\n")
        self.write("docs/ar/p0.md", AR.format(n=0) + "\nاقرأ [الخطة](../plan.txt).\n")
        self.write("docs/plan.txt", "One.\n")
        self.audit()
        self.assertEqual(self.audit(), NOTHING)
        self.write("docs/plan.txt", "Two.\n")
        self.assertIn("ar/p0.md", self.audit()["pairs"])

    def test_a_changed_term_and_a_changed_rule(self):
        self.describe(more='\n[[terms]]\nid = "hall"\nnames = { en = ["hall"], ar = ["قاعة", "القاعة"] }\n')
        found = self.audit()
        self.assertEqual((len(found["pairs"]), len(found["pages"]) > 0, found["statements"] > 0), (PAGES, True, True))
        self.describe(more='\n[[terms]]\nid = "hall"\nnames = { en = ["hall"], ar = ["قاعة", "القاعة"] }\n', pairs=PAIRS + 'review = true\n')
        self.assertEqual(len(self.audit()["pairs"]), PAGES)
        self.assertEqual(self.told["state"]["versions"], {"insufficient": PAGES})

    def test_another_moment(self):
        """Nothing is compared for another day, unless a statement begins or ends between them."""
        self.assertEqual(self.audit("--as-of", "2027-07-03T00:00:00Z"), NOTHING)
        self.write("docs/en/p2.md", EN.format(n=2) + "\nUntil 31 December 2027, parcels are free.\n")
        self.audit()
        self.assertEqual(self.audit("--as-of", "2027-08-01T00:00:00Z"), NOTHING)
        self.assertGreater(self.audit("--as-of", "2028-02-01T00:00:00Z")["statements"], 0)

    def test_another_release_and_other_rules(self):
        for target in (patch.object(unchanged, "__version__", "9.9.9"), patch("kazproof.evidence.assess.ENGINE", "other")):
            with target:
                self.assertEqual(len(self.audit()["pairs"]), PAGES)
        with patch.object(comparing, "VERSION", "other"):
            self.assertGreater(self.audit()["statements"], 0)

    def test_a_person_changes_a_statement(self):
        listed = self.result("statements", self.config, "--path", "en/p0.md")["statements"]
        claim = next(x["claim"] for x in listed if "hall" in x["text"])
        self.cli("review", "classify", self.config, claim, "--as", "narrative", "--reason", "x", "--actor", "rana")
        self.assertGreater(self.audit()["statements"], 0)

    def test_a_sentence_with_evidence_that_its_page_lost(self):
        """Somebody confirmed that it differs, so only the evaluation finds out that it is gone. Until then the comparison takes it for one that stands there, and does not tell that the page says nothing about the rule any more."""
        rules = ["Gloves must be worn at the kiln.", "The kiln reaches 1200 °C.", "Food must stay outside of the kiln room."]
        self.write("rules/kiln.md", "# Kiln\n\n" + "\n\n".join(rules) + "\n")
        self.write("docs/en/kiln.md", "# Kiln\n\n" + "\n\n".join(rules).replace("1200", "1100") + "\n")
        self.ready()
        wrong = next(x["comparison"] for x in self.result("compare", self.config, "--relation", "conflict", code=None)["comparisons"] if "1200" in x["governing"]["text"])
        self.cli("review", "accept", self.config, wrong, "--reason", "x", "--actor", "rana")
        self.audit()
        self.write("docs/en/kiln.md", "# Kiln\n\n" + "\n\n".join(rules[::2]) + "\n")
        self.audit()
        self.audit()
        self.assertEqual(self.audit(), NOTHING)
        self.assertEqual([x["other"] for c in self.result("compare", self.config, "--relation", "missing", code=None)["comparisons"] for x in c["differences"]], ["not on docs/en/kiln.md", "not on docs/ar/p0.md"])  # The second one is the rule about invoices.
        before = self.stored()
        with patch.object(comparing, "VERSION", "other"):
            self.assertGreater(self.audit()["statements"], 0)
        self.assertEqual(self.stored(), before)

    def test_everything_can_be_compared_anew(self):
        with self.counted() as found:
            self.cli("watch", self.config, "--full", code=None)
        self.assertEqual(len(found["pairs"]), PAGES)
        self.assertEqual(self.audit(), NOTHING)

    def test_a_check_of_a_few_statements_forgets_no_pair(self):
        """`watch` looks only at what changed. What it did not look at is still known afterwards."""
        self.write("docs/en/p1.md", EN.format(n=1) + "\nParking is free.\n")
        with self.counted() as found:
            self.cli("watch", self.config, code=None)
        self.assertEqual(found["pairs"], ["ar/p1.md"])
        self.assertEqual(self.audit(), NOTHING)

    def test_an_answer_of_an_earlier_audit_is_left_out_nowhere(self):
        """No evidence is named for the statement, but a decision speaks of it. It is one of the few that every check looks at."""
        with Store.open(load_project(self.config).state) as store:
            place = next(o for o in store.heads("occurrence") if o.path == "en/p0.md")
            project = load_project(self.config)
            left = lambda: auditing.unasked(store, auditing.assessor(store, project, "2027-07-02T00:00:00Z"))  # noqa: E731
            self.assertIn(place.id, left())
            with store.change("import", actor="test") as change:
                change.save(r.Decision(id="decision:before", rev=1, project=store.project, occurrence=place.ref, question="obligation", verdict="supported", reason="x", method="import", actor="omar", decided_at="2027-01-01T00:00:00Z", dependency_key="0" * 64, basis="imported"))
            self.assertNotIn(place.id, left())
            self.assertEqual([x.question for x in auditing.assessor(store, project, "2027-07-02T00:00:00Z").assess(place.id)], ["obligation"])

    def test_content_that_was_lost_is_no_loss(self):
        """What a check kept about its pairs is no part of the history."""
        with Store.open(load_project(self.config).state) as store:
            kept = store.latest("audit").stats["compared"]
            store.blobs.path(kept).unlink()
        self.assertEqual(len(self.audit()["pairs"]), PAGES)
        self.assertEqual(self.audit(), NOTHING)


class ShownTests(AgainCase):
    def test_a_site_is_compared_again_as_a_whole(self):
        """Its pages explain each other: one can tell where the text of another one comes from."""
        site = '\n[[sites]]\nid = "site"\nsource = "docs"\nrendered = "web"\npages = [{ from = "en/{page}.md", to = "{page}/index.html" }]\n'
        self.configure(source_toml("docs", extra='locales = { ar = ["ar/**"] }'), source_toml("web"), rules=site)
        from kazproof.evidence.site import Publication
        for n in range(2):
            self.write(f"web/p{n}/index.html", page(f"<h1>Returns {n}</h1><p>Returns are possible within 14 days.</p><p>The shop in hall {n} opens at 09:30.</p>"))
        calls, check = [], Publication.check

        def checked(this, kind, path):
            calls.append(path)
            return check(this, kind, path)
        with patch.object(Publication, "check", checked):
            self.cli("audit", self.config, code=None)
            every = len(calls)
            calls.clear()
            self.cli("audit", self.config, code=None)
            self.assertEqual((every > 2, calls), (True, []))
            self.write("web/p1/index.html", page("<h1>Returns 1</h1><p>Returns are possible within 30 days.</p>"))
            self.cli("audit", self.config, code=None)
            self.assertEqual(len(calls), every)


class RememberedTests(AgainCase):
    """What a window put together for one page serves the next one, and never tells an older state."""

    def looks(self) -> list:
        """The pages of the window that count and list everything."""
        told = [overview.status(self.config), searching.search(self.config, limit=200), searching.search(self.config, states=searching.STATES, text="14", limit=200), listing.documents(self.config), listing.documents(self.config, path="en/p1.md"),
                listing.statements(self.config), *(listing.statements(self.config, lacking=x) for x in auditing.LACKING), reviewing.queue(self.config), grouping.listing(self.config), upcoming.upcoming(self.config, limit=10)]
        return [{k: v for k, v in x.result.items() if k != "seen_at"} for x in told]

    def compared(self, what: str) -> None:
        found = self.looks()
        with patch.object(reader.Reader, "_known", {}), patch.object(listing, "_HELD", {}):
            for one, other in zip(found, self.looks()):
                self.assertEqual(one, other, what)
        project = load_project(self.config)
        with Store.open(project.state) as store:
            known = reader.quick(store)
            for item in searching.all_entries(store, project, "2027-07-02T00:00:00Z"):
                self.assertEqual(item.said(known), searching._words(item.make(known)), f"{what}: the words of a piece that nobody put together")
            worker = auditing.assessor(store, project, "2027-07-02T00:00:00Z")
            left = auditing.unasked(store, worker)
            self.assertGreater(len(left), 0)
            self.assertEqual({i for i in left if worker.assess(i)}, set(), f"{what}: nothing is left out that has an answer")

    def test_after_every_kind_of_change(self):
        self.write("rules/more.md", "# More rules\n\nReturns are possible within 21 days.\n\nParcels must be closed.\n")
        self.write("docs/en/p1.md", EN.format(n=1).replace("14", "30") + "\nParcels can be open.\n")
        self.write("docs/ar/p2.md", AR.format(n=2).replace("14", "40"))
        self.ready()
        self.compared("the first look")
        say = lambda name, ident, *more: self.cli("review", name, self.config, ident, *more, "--reason", f"{name} it", "--actor", "rana", code=None)  # noqa: E731
        items = lambda **chosen: searching.search(self.config, limit=200, **chosen).result["items"]  # noqa: E731
        first = items(kinds=["comparison"])
        self.assertGreater(len(first), 2)
        say("dismiss", first[0]["id"])
        self.compared("a difference was set aside")
        self.assertNotIn(first[0]["id"], [x["id"] for x in items()])
        say("accept", next(x["id"] for x in first[1:] if x["relation"] in comparing.PAIRED))
        self.compared("a difference was confirmed")
        finding = items(kinds=["finding"])[0]["id"]
        say("triage", finding, "--status", "triaged", "--severity", "Low")
        self.compared("somebody confirmed a finding")
        self.assertEqual([x["severity"] for x in items(kinds=["finding"], states=searching.STATES) if x["id"] == finding], ["Low"])
        claim = self.result("statements", self.config, "--path", "en/p1.md")["statements"][-1]["claim"]
        self.cli("review", "classify", self.config, claim, "--as", "narrative", "--reason", "x", "--actor", "rana")
        self.compared("a statement was classified")
        self.audit()
        self.compared("another check")
        self.write("docs/ar/p0.md", AR.format(n=0) + "\nالموقف مجاني.\n")
        self.write("docs/en/p7.md", "# Parking\n\nReturns are possible within 60 days.\n")
        self.cli("watch", self.config, code=None)
        self.compared("pages changed")
        self.write("docs/ar/p2.md", AR.format(n=2))
        self.audit()
        self.compared("a finding was corrected")
        (self.base / "docs/en/p1.md").unlink()
        self.audit()
        self.compared("a page is gone")

    def test_a_check_that_stopped_before_the_last_one(self):
        """Only one that began later still waits for somebody who goes on with it."""
        self.ready()
        with Store.open(load_project(self.config).state) as store:
            store.start_run("link", "f" * 64, owner="kim")
        self.assertEqual(overview.status(self.config).result["interrupted"]["operation"], "link")
        self.write("docs/en/p1.md", EN.format(n=1).replace("14", "30"))
        self.audit()
        self.assertIsNone(overview.status(self.config).result["interrupted"])

    def test_what_was_taken_back_is_not_remembered(self):
        """A trial writes and takes everything back. The next real change has the same number."""
        self.ready()
        self.compared("the first look")
        self.write("docs/en/p1.md", EN.format(n=1).replace("14", "30"))
        self.cli("impact", self.config, "--keep-nothing", code=None)
        self.compared("after the trial")
        self.write("docs/en/p1.md", EN.format(n=1).replace("14", "50"))
        self.audit()
        self.compared("after the change")

    def test_pages_that_ask_while_somebody_decides(self):
        """The window answers several questions at once. Whatever else is written meanwhile, no answer fails, and the last one is right."""
        self.write("docs/en/more.md", "# More\n\n" + "".join(f"Returns in hall {n} are possible within {n + 20} days.\n\n" for n in range(30)))
        self.ready()
        idents = [x["id"] for x in searching.search(self.config, kinds=["comparison"], limit=200).result["items"]]
        asks = [lambda: searching.search(self.config, limit=5), lambda: overview.status(self.config), lambda: listing.statements(self.config, lacking="evidence", limit=1)]
        with ThreadPoolExecutor(3) as pool:
            for ident in idents[:6]:
                answers = [pool.submit(x) for x in asks for _ in range(2)]
                comparing.answer(self.config, [ident], accept=False, reason="x", actor="rana")
                self.assertTrue(all(x.result(60).result for x in answers))
                self.assertNotIn(ident, [x["id"] for x in searching.search(self.config, kinds=["comparison"], limit=200).result["items"]])
        self.compared("after six decisions")

    def test_a_decision_between_two_looks_of_one_page(self):
        """Another window decides after a page began to ask and before it wrote down for which state its answer holds. The next page has to see that decision."""
        self.write("docs/en/more.md", "# More\n\n" + "".join(f"Returns are possible within {n + 20} days.\n\n" for n in range(4)))
        self.ready()
        pick = lambda kinds: [x["comparison"] for x in self.result("compare", self.config, *(y for k in kinds for y in ("--relation", k)), code=None)["comparisons"]]  # noqa: E731
        found, agreeing = pick(["conflict"]), pick(comparing.AGREES)
        searching.search(self.config)

        def meanwhile(real, ident, decided):
            def asked(*args):
                came = real(*args)
                if not decided:
                    decided.append(ident)
                    comparing.answer(self.config, [ident], accept=False, reason="x", actor="omar")
                return came
            return asked
        comparing.answer(self.config, [found[0]], accept=False, reason="x", actor="rana")
        overview.status(self.config)  # It has read this state already.
        with patch.object(searching, "quick", meanwhile(searching.quick, found[1], [])):
            searching.search(self.config)
        self.assertNotIn(found[1], [x["id"] for x in searching.search(self.config, limit=200).result["items"]])
        self.assertIn(found[2], [x["id"] for x in searching.search(self.config, limit=200).result["items"]])
        with patch.object(listing, "once", meanwhile(listing.once, agreeing[0], [])):
            listing.statements(self.config, lacking="agrees")
        self.compared("two decisions between two looks")

    def test_a_list_shows_nothing_that_somebody_altered(self):
        """Lists read only a few fields of each record, and each record is held against its digest as before."""
        self.write("docs/en/p1.md", EN.format(n=1).replace("14", "30"))
        self.ready()
        for look in (searching.search, listing.statements, reviewing.queue, overview.status):
            self.assertTrue(look(self.config).lines)
        with closing(sqlite3.connect(self.config.parent / ".kazproof" / "kazproof.sqlite3")) as db:
            rule = db.execute("SELECT sql FROM sqlite_master WHERE name='revision_update'").fetchone()[0]
            db.execute("DROP TRIGGER revision_update")
            db.execute("UPDATE revision SET body=replace(body, '30 days', '31 days') WHERE id LIKE 'claim:%'")
            db.execute(rule)
            db.commit()
        with patch.object(reader.Reader, "_known", {}), patch.object(listing, "_HELD", {}):
            for look in (searching.search, reviewing.queue, overview.status, reporting.report):
                with self.subTest(look), self.assertRaisesRegex(IntegrityError, "was altered after it was written"):
                    look(self.config)

    def test_a_decision_reads_only_what_is_new(self):
        """With 60,000 differences every decision took as long as the first look."""
        self.write("docs/en/more.md", "# More\n\n" + "".join(f"Returns in hall {n} are possible within {n + 20} days.\n\n" for n in range(40)))
        self.write("docs/ar/p1.md", AR.format(n=1).replace("14", "30"))
        self.ready()
        self.looks()
        first = searching.search(self.config, kinds=["comparison"], limit=200).result["items"]
        self.assertGreater(len(first), 30)
        self.cli("review", "dismiss", self.config, first[0]["id"], "--reason", "x", "--actor", "rana")
        read, made, checked, apart = [], [], Store._checked, searching._apart
        values, proven = Store.values, Store.proven

        def scanned(this, kind, *names, **fields):
            if kind in reader.BIG:
                made.append(kind)
            return values(this, kind, *names, **fields)

        def loaded(this, kind, *names):
            made.append(kind)
            return proven(this, kind, *names)
        with patch.object(Store, "_checked", staticmethod(lambda body, checksum, ref: read.append(ref) or checked(body, checksum, ref))), patch.object(Store, "values", scanned), patch.object(Store, "proven", loaded), \
                patch.object(searching, "_apart", lambda *args: made.append(args[1]) or apart(*args)):
            after = searching.search(self.config, kinds=["comparison"], limit=1, around=first[1]["id"]).result
            overview.status(self.config)
        self.assertEqual((after["found"], after["around"]["at"]), (len(first) - 1, 0))
        self.assertEqual(made, [], "nothing is put together again, and no kind of record is read as a whole")
        self.assertLess(len(read), 25)
        self.assertGreater(len(searching.search(self.config, kinds=["finding"]).result["items"]), 0)
        self.assertEqual([x for x in read if x.startswith("finding:")], [], "the list forgot what the overview had read")


class StoppedTests(AgainCase):
    """Long work says what it does and how much of it is done. It ends soon wherever it is, and goes on there."""

    CHECK = {"Reading the pages of docs": 2 * PAGES, "Reading the pages of rules": 1, "Collecting the statements of docs": 0, "Collecting the statements of rules": 0, "Looking at the words of every statement": 0, "Comparing the documents with those that decide": 0, "Noting the differences": 0,
             "Comparing the documents with each other": 0,
             "Looking for the pages that belong together": PAGES, "Checking every statement and every pair of pages": 0}

    def setUp(self):
        super().setUp()
        for target in (patch.object(extracting, "PAGES", 2), patch.object(auditing, "BATCH", 4), patch.object(comparing, "BATCH", 4)):
            target.start()
            self.addCleanup(target.stop)

    def check(self) -> None:
        comparing.compare(self.config, actor="rana")
        auditing.audit(self.config, actor="rana", capture=False)

    @contextmanager
    def heard(self, stop: tuple[str, int] | None = None):
        """What the work says. It is told to end at this piece of this part."""
        found: list[tuple[str, int, int]] = []
        with telling(lambda *said: found.append(said)), stoppable(lambda: stop is not None and bool(found) and found[-1][:2] == stop):
            yield found

    def found(self) -> list[tuple]:
        """What the check knows at its end, whatever way led there. A date of today is no part of it."""
        with Store.open(load_project(self.config).state) as store:
            return [*sorted((c.id, c.status, c.relation) for c in store.heads("comparison")), *sorted((d.id, d.verdict, d.reason) for d in store.heads("decision")), *sorted((o.id, o.status) for o in store.heads("occurrence"))]

    def test_every_long_part_says_how_far_it_is(self):
        with self.heard() as found:
            self.check()
            reporting.report(self.config, formats=["html", "json"])
        self.assertEqual({x[0] for x in found}, {*self.CHECK, "Putting the report together", "Writing the report"})
        for text, whole in self.CHECK.items():
            parts = [(done, of) for said, done, of in found if said == text]
            self.assertTrue(all(done < of for done, of in parts), text)
            if whole:
                self.assertEqual(parts, [(n, whole) for n in range(whole)], text)
        for text in {x[0] for x in found}:
            self.assertRegex(sentence(text) or "", "[\u0600-\u06ff]", text)

    def test_a_check_ends_in_every_part_and_goes_on_there(self):
        with self.heard() as found:
            self.check()
        whole, places = self.found(), {text: [x[1] for x in found if x[0] == text] for text in self.CHECK}
        state = load_project(self.config).state
        for text, numbers in places.items():
            with self.subTest(text):
                shutil.rmtree(state)
                self.cli("init", self.config)
                stop = text, numbers[len(numbers) // 2]
                with self.assertRaisesRegex(Cancelled, "everything that was stored until now is kept|repeat the command to continue"), self.heard(stop) as before:
                    self.check()
                self.assertEqual(before[-1][:2], stop, "nothing more was done")
                with self.heard() as after:
                    observing.resume(self.config, actor="rana")
                    self.check()
                self.assertEqual(self.found(), whole)
                read = [sum(x[0] == "Reading the pages of docs" for x in said) for said in (before, after)]
                stored = (read[0] - 1) // 2 * 2 if text == "Reading the pages of docs" else read[0]
                self.assertEqual((read[1], stored <= 2 * PAGES), (2 * PAGES - stored, True), "what was stored is not read again")

    def test_a_stopped_evaluation_goes_on_behind_its_last_batch(self):
        text = "Checking every statement and every pair of pages"
        with self.heard((text, 9)) as before, self.assertRaises(Cancelled):
            self.check()
        with self.heard() as after:
            observing.resume(self.config, actor="rana")
        first = next(x for x in after if x[0] == text)
        self.assertEqual((first[1], first[2]), (8, before[-1][2]))

    def test_a_report_ends_too(self):
        self.check()
        for stop in (("Putting the report together", 1), ("Writing the report", 1)):
            with self.subTest(stop), self.assertRaises(Cancelled), self.heard(stop):
                reporting.report(self.config, formats=["html", "json"])
            self.assertFalse((self.base / "reports").exists())
        for form in ("html", "json"):
            said, asked = [], []

            def stop() -> bool:
                asked.extend(said[-1:])
                return asked.count("Writing the report") > 3  # in the middle of a table
            with self.subTest(form), self.assertRaises(Cancelled), telling(lambda text, done, whole: said.append(text)), stoppable(stop):
                reporting.report(self.config, formats=[form])
            self.assertEqual(asked.count("Writing the report"), 4)


if __name__ == "__main__":
    unittest.main()
