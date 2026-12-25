"""The area `review` of the window: the list of what waits, one piece with both sides, and the decisions. Each one is the console command of the same name."""
from __future__ import annotations

from collections import Counter
import json
import os
from pathlib import Path
import re
import shutil
import sys
import threading
import time
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests")]

from kazproof.app import comparing, searching, showing
from kazproof.domain import records as r
from kazproof.interfaces.window import server
from kazproof.project import load_project
from kazproof.report.places import split
from kazproof.report.sentences import REFUSALS
from kazproof.report.texts import VALUES
from kazproof.storage import database
from kazproof.storage.store import Store
from support.browser import CHROME, Browser
from support.desk import AR, EN, KEPT, MARKED, SCRIPT, DeskCase
from support.office import docx, par, run
from support.paper import line, simple
from support.models import AssistCase, Fake, quoting
from support.project import ProjectCase, source_toml
from support.window import WindowCase

TEXTS = {x: json.loads((server.WEB / "texts" / f"review.{x}.json").read_text(encoding="utf-8")) for x in ("en", "ar")}
PAGE = "".join((server.WEB / "pages" / x).read_text(encoding="utf-8") for x in ("review.js", "evidence.js"))


def say(name: str, language: str = "en", **values: object) -> str:
    text = TEXTS[language][f"review.{name}"]
    for key, value in values.items():
        text = text.replace(f"{{{key}}}", str(value))
    return text


class ReviewCase(WindowCase, DeskCase):
    """The project of `DeskCase` in a window of a person called Rana."""

    def setUp(self):
        super().setUp()
        self.home.set(person="Rana")
        self.project = self.known()

    def looked(self, ident: str) -> dict:
        return self.ask("review.show", project=self.project, id=ident)["result"]

    def do(self, name: str, ident: str, *, state: str = "done", reason: str = "Read both", **given) -> dict:
        return self.job(f"review.{name}", project=self.project, id=ident, reason=reason, state=state, **given)

    def without(self, text: str) -> str:
        """The place of a statement that no evidence is named for."""
        return next(x["occurrence"] for x in self.result("statements", self.config)["statements"] if text in x["text"] and x["source"] != "policy" and not x["evidence"])

    def last(self) -> int:
        with Store.open(load_project(self.config).state, readonly=True) as store:
            return store.last_event()


class ActionTests(ReviewCase):
    DECISIONS = {  # by the kind of a piece: the action, what it is given, and the same words for the console
        "conflict": [("accept", {}, ()), ("dismiss", {}, ())],
        "undecided": [("decide", {"verdict": x}, ("--verdict", x)) for x in ("supported", "contradicted", "insufficient")],
        "unclassified": [("classify", {"as": x}, ("--as", x)) for x in showing.SORTS],
        "finding": [("triage", {"status": "triaged"}, ("--status", "triaged")), ("triage", {"status": "deferred"}, ("--status", "deferred")), ("triage", {"status": "accepted", "until": "2099-01-01"}, ("--status", "accepted", "--until", "2099-01-01T00:00:00Z")),
                    ("triage", {"owner": "product", "severity": "High", "impact": "Readers lose records"}, ("--owner", "product", "--severity", "High", "--impact", "Readers lose records"))],
    }

    def records(self, config: Path) -> Counter[str]:
        """Everything that is stored, without the times and numbers that every run has anew."""
        with Store.open(load_project(config).state, readonly=True) as store:
            found = [json.dumps(r.to_wire(x), sort_keys=True, default=str) for kind in ("finding", "comparison", "decision", "claim", "occurrence", "selector", "evidence", "binding") if kind in store.kinds() for x in store.heads(kind)]
        return Counter(re.sub(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(\.\d+)?Z", "TIME", x) for x in found)

    def test_every_decision_gives_the_record_of_the_console(self):
        whole = self.base.parent / f"{self.base.name}-whole"
        self.addCleanup(shutil.rmtree, whole, True)
        shutil.copytree(self.base, whole)
        tried = set()
        for kind, ways in self.DECISIONS.items():
            for name, given, words in ways:
                with self.subTest(kind, name=name, given=given):
                    ident = self.of(kind)
                    self.do(name, ident, reason="Looked at -- both", **given)
                    self.cli("review", name, whole / "project.toml", ident, *words, "--reason", "Looked at -- both", "--actor", "Rana")
                    mine, other = self.records(self.config), self.records(whole / "project.toml")
                    self.assertEqual((mine - other, other - mine), (Counter(), Counter()))
                    self.assertIn("Rana", [x["actor"] for x in self.looked(ident)["history"]])
                    tried.add(name)
                    for root in (self.base, whole):  # Back to the beginning, where the next one is possible again.
                        shutil.rmtree(root / ".kazproof", ignore_errors=True)
                    for command in (("init",), ("claims", "claims.toml"), ("extract",), ("compare",), ("audit",)):
                        for root in (self.base, whole):
                            self.cli(command[0], root / "project.toml", *(root / x for x in command[1:]), code=None)
        self.assertEqual(tried, {"accept", "dismiss", "decide", "classify", "triage"})  # `withdraw` and `remove` follow below.

    def test_withdrawing_and_removing(self):
        ident = self.of("finding")
        self.assertIn("nobody has looked", self.do("withdraw", ident, state="failed")["error"])
        self.do("decide", self.looked(ident)["decision"], verdict="supported")
        self.assertIn("somebody else has to", self.do("withdraw", ident, state="failed")["error"])  # The same person cannot say both.
        self.home.set(person="Kim")
        self.do("withdraw", ident)
        self.assertEqual((self.looked(ident)["status"], self.looked(ident)["state"], self.looked(ident)["answers"]), ("withdrawn", "closed", ["supported", "contradicted", "insufficient"]))
        self.write("help/en/records.md", f"# Records\n\n{KEPT}\n")
        self.cli("watch", self.config, code=None)
        self.do("remove", "occ:letters-en")
        with Store.open(load_project(self.config).state, readonly=True) as store:
            self.assertEqual(store.get("occ:letters-en").state, "removed")

    def test_naming_evidence_gives_the_record_of_the_console(self):
        whole = self.base.parent / f"{self.base.name}-whole"
        self.addCleanup(shutil.rmtree, whole, True)
        shutil.copytree(self.base, whole)
        ident, other = self.without(EN), self.without("<script>")
        policy = {"source": "policy", "path": "lending.md", "question": "obligation"}
        product = {"source": "product", "path": "settings.toml"}
        for place, given, words in (
                (ident, {**product, "way": "key", "what": "retention.days", "limit": "maximum"}, ("--source", "product", "--path", "settings.toml", "--key", "retention.days", "--limit", "maximum")),
                (ident, {**product, "way": "key", "what": "retention.days", "limit": "minimum"}, ("--source", "product", "--path", "settings.toml", "--key", "retention.days", "--limit", "minimum")),
                (ident, {**policy, "way": "quote", "what": "A book is returned within 21 days."}, ("--source", "policy", "--path", "lending.md", "--quote", "A book is returned within 21 days.", "--question", "obligation")),
                (ident, {**policy, "way": "lines", "what": "3-5", "context": True}, ("--source", "policy", "--path", "lending.md", "--lines", "3-5", "--question", "obligation", "--context")),
                (other, {"source": "product", "path": "notes.md", "way": "file"}, ("--source", "product", "--path", "notes.md"))):
            with self.subTest(given):
                self.do("link", place, reason="Looked at -- both", **given)
                self.cli("review", "link", whole / "project.toml", place, *words, "--reason", "Looked at -- both", "--actor", "Rana")
                self.assertEqual(self.records(self.config), self.records(whole / "project.toml"))
        first = self.looked(ident)["links"][0]
        for given, words in (({"selector": first["selector"], "question": first["question"]}, ("--selector", first["selector"], "--question", first["question"])), ({}, ())):
            with self.subTest(given):
                self.do("unlink", ident, reason="Not this one", **given)
                self.cli("review", "unlink", whole / "project.toml", ident, *words, "--reason", "Not this one", "--actor", "Rana")
                self.assertEqual(self.records(self.config), self.records(whole / "project.toml"))
        self.assertEqual(self.looked(ident)["links"], [])
        self.assertEqual({x["about"] for x in self.looked(ident)["history"] if x["person"]}, {"binding"})

    def test_evidence_that_cannot_be_named(self):
        ident, before = self.without(EN), self.last()
        key = {"source": "product", "path": "settings.toml", "way": "key", "what": "retention.days"}
        for change, told in (({"what": "retention.weeks"}, "no key matches"), ({"path": "nowhere.toml"}, "nowhere.toml"), ({"source": "elsewhere"}, "elsewhere"), ({"what": " "}, "say what the evidence is"), ({"way": "lines", "what": "--key=x"}, "names no lines"),
                             ({"way": "quote", "what": "--context"}, "no quote matches"), ({"path": ""}, "choose the file"), ({"path": "../project.toml"}, "project.toml")):
            with self.subTest(change):
                self.assertIn(told, self.do("link", ident, state="failed", **{**key, **change})["error"])
        for change, told in (({"way": "actor"}, "way"), ({"limit": "most"}, "limit"), ({"question": "truth"}, "question"), ({"actor": "Kim"}, "actor")):
            self.assertIn(told, self.call("/api/start/review.link", project=self.project, id=ident, reason="Read", **{**key, **change})["error"])
        self.assertIn("reason", self.do("link", ident, state="failed", reason=" ", **key)["error"])
        self.do("unlink", ident, state="failed")
        self.home.set(person="")
        for name, given in (("link", key), ("unlink", {})):
            self.assertIn("say who you are first", self.do(name, ident, state="failed", **given)["error"])
        self.assertEqual(self.last(), before)

    def test_evidence_about_an_older_state(self):
        ident, key = self.without(EN), {"source": "product", "path": "settings.toml", "way": "key", "what": "retention.days"}
        self.do("link", ident, **key)
        seen = self.looked(ident)["seen"]
        self.do("unlink", ident)  # Somebody else was faster.
        before = self.last()
        for name, given in (("link", {**key, "limit": "minimum"}), ("unlink", {})):
            self.assertIn("changed", self.do(name, ident, state="failed", seen=seen, **given)["error"])
        self.assertEqual(self.last(), before)
        self.do("link", ident, seen=self.looked(ident)["seen"], **key)

    def test_the_page_says_what_the_next_check_does(self):
        ident = self.without(EN)
        for given in ({"limit": "maximum"}, {"limit": "minimum"}, {}):
            with self.subTest(given):
                self.do("link", ident, source="product", path="settings.toml", way="key", what="retention.days", **given)
                told = self.looked(ident)["outlook"][0]
                self.job("review.check", project=self.project)
                with Store.open(load_project(self.config).state, readonly=True) as store:
                    now = [x for x in store.heads("decision") if x.occurrence.startswith(ident) and x.question == "behavior"]
                self.assertEqual([(x.verdict, x.reason) for x in now], [(told["verdict"], told["reason"])])
                weak = [x["occurrence"] for x in self.ask("review.lacking", project=self.project, what="proof")["result"]["statements"]]
                self.assertEqual(ident in weak, told["verdict"] == "insufficient")  # It is in no other list, and still keeps the check incomplete.
                self.do("unlink", ident)

    def test_words_that_stand_twice_in_a_word_or_pdf_file(self):
        """Such a file has no lines, so the place has a name. It is followed when the file changes, and the same words elsewhere never take its place."""
        said = "Kept for 14 days."
        word = lambda *texts: docx("".join(par(run(x)) for x in texts))  # noqa: E731
        paper = lambda *texts: simple("\n".join(line(x, 20, 170 - 40 * n) for n, x in enumerate(texts)))  # noqa: E731
        ident = self.without(EN)
        for name, make in (("rules.docx", word), ("rules.pdf", paper)):
            with self.subTest(name):
                self.write(f"product/{name}", make(said, "Returned later.", said))
                self.cli("audit", self.config, code=None)
                parts = self.ask("review.parts", project=self.project, source="product", path=name)["result"]["parts"]
                self.assertEqual([(x["text"], x["repeated"]) for x in parts], [(said, True), ("Returned later.", False), (said, True)])
                self.assertEqual(len({x["at"] for x in parts}), 3)
                words = ("--source", "product", "--path", name, "--quote", said)
                self.say("link", ident, *words, code=2)
                self.assertIn("2 places match", self.stderr)
                self.assertIn("Name one with --at", self.stderr)
                self.say("link", ident, *words, "--at", "/body/p[99]", code=2)
                self.say("link", ident, *words, "--at", parts[1]["at"], code=2)  # Other words stand there.
                self.say("link", ident, "--source", "product", "--path", name, "--at", parts[2]["at"], code=2)
                self.say("link", ident, *words, "--at", parts[2]["at"])
                self.do("link", ident, source="product", path=name, way="quote", what=said, at=parts[2]["at"])  # The window says the same.
                link, = self.looked(ident)["links"]
                self.assertEqual((link["side"]["text"], link["side"]["at"]), (said, parts[2]["at"]))
                self.assertEqual(link["place"], f"product/{name} {parts[2]['at']}")  # The window and the reports have words for this name.
                self.assertIsNotNone(split(link["place"], "ar"))
                self.cli("watch", self.config, "--no-snapshot", code=None)
                self.write(f"product/{name}", make("News come first.", said, "Returned later.", said))
                self.cli("audit", self.config, code=None)
                link, = self.looked(ident)["links"]
                now = self.ask("review.parts", project=self.project, source="product", path=name)["result"]["parts"]
                self.assertEqual((link["side"]["read"], link["side"]["at"]), ("resolved", now[3]["at"]))
                self.write(f"product/{name}", make("News come first.", said, "Returned later."))
                self.cli("audit", self.config, code=None)
                link, = self.looked(ident)["links"]
                self.assertNotIn(link["side"] and link["side"]["read"], ("resolved", "moved"), link)
                self.say("unlink", ident)

    def test_statements_without_evidence_are_those_that_the_check_counts(self):
        for what in ("evidence", "agrees", "proof"):
            self.assertEqual(self.ask("review.lacking", project=self.project, what=what)["result"], json.loads(self.cli("statements", self.config, "--lacking", what, "--limit", "50", "--json"))["result"])
        self.assertEqual(self.ask("review.lacking", project=self.project, what="evidence")["result"]["total"], self.ask("results.status", project=self.project)["result"]["standing"]["unlinked"])

    def pairs(self) -> list[dict]:
        return self.ask("review.lacking", project=self.project, what="agrees")["result"]["statements"]

    def status_of(self, *idents: str) -> list[str]:
        with Store.open(load_project(self.config).state, readonly=True) as store:
            return [store.get(x).status for x in idents]

    def test_only_the_pairs_that_somebody_saw_are_confirmed(self):
        self.write("policy/lending.md", "# Lending\n\nA book is returned within 21 days.\n\nOnly librarians can delete a member account.\n\nMembers can borrow 5 books.\n")
        self.write("help/en/again.md", "# Again\n\nA book is returned within 21 days.\n\nOnly librarians can delete a member account.\n")
        self.write("help/en/once.md", "# Once\n\nBooks are returned within 21 days.\n\nMembers may borrow 5 books.\n")
        self.job("results.check", project=self.project)
        before = self.ask("results.status", project=self.project)["result"]["standing"]
        found, told = self.pairs(), self.ask("review.lacking", project=self.project, what="agrees")["result"]
        self.assertEqual((len(found), told["same"], told["confirmed"]), (before["agreeing"], 2, 0))
        near = [x for x in found if x["agrees_with"]["relation"] == "agrees"]
        self.assertTrue(near)
        for x in found:  # Both sentences to their end, with every number marked.
            for side in (x, x["agrees_with"]):
                self.assertEqual("".join(y["text"] for y in side["pieces"]), side["text"])
                self.assertEqual(re.findall(r"\d+", side["text"]), re.findall(r"\d+", " ".join(y["text"] for y in side["pieces"] if y["marked"])))
        self.home.set(person="")
        self.assertIn("say who you are", self.job("review.agree", state="failed", project=self.project, reason="x")["error"])
        self.home.set(person="Rana")
        idents = [x["agrees_with"]["comparison"] for x in found]
        self.assertIn("not wait for an answer", self.job("review.agree", state="failed", project=self.project, reason="x", pairs=[found[0]["agrees_with"]["seen"], f"{self.of('comparison')}@1"])["error"])
        self.assertIn("at most 25", self.job("review.agree", state="failed", project=self.project, reason="x", pairs=[f"comparison:{n:026}@1" for n in range(26)])["error"])
        older = found[0]["agrees_with"]["comparison"]
        self.assertTrue(self.job("review.agree", state="failed", project=self.project, reason="x", pairs=[f"{older}@7"])["error"], "somebody else changed this pair after the page showed it")
        self.assertEqual(set(self.status_of(*idents)), {"open"}, "nothing was recorded")
        self.job("review.agree", project=self.project, reason="The same rules")  # Without names only what has the same words, never what only seems to say the same.
        self.assertEqual({x["agrees_with"]["relation"] for x in self.pairs() if x["agrees_with"]["confirmed"]}, {"same"})
        self.assertEqual(self.status_of(*(x["agrees_with"]["comparison"] for x in near)), ["open"] * len(near))
        self.assertIn("exactly the same words", self.job("review.agree", state="failed", project=self.project, reason="x")["error"])
        self.job("review.agree", project=self.project, reason="Compared", pairs=[near[0]["agrees_with"]["seen"]])
        self.assertEqual(self.status_of(*(x["agrees_with"]["comparison"] for x in near)), ["accepted", *["open"] * (len(near) - 1)])
        for x in near[1:]:
            self.job("review.dismiss", project=self.project, id=x["agrees_with"]["comparison"], seen=[x["agrees_with"]["seen"]], reason="Another thing")
        self.job("results.check", project=self.project)
        after = self.ask("results.status", project=self.project)["result"]["standing"]
        self.assertEqual((after["agreeing"], after["unlinked"] - before["unlinked"], after["verdicts"].get("supported", 0) - before["verdicts"].get("supported", 0)), (0, len(near) - 1, len(found) - len(near) + 1))
        self.assertIn("no agreement waits", self.job("review.agree", state="failed", project=self.project, reason="x")["error"])

    def test_a_pair_that_says_something_else_now_is_not_confirmed(self):
        self.write("help/en/again.md", "# Again\n\nOnly librarians can delete a member account.\n")
        self.job("results.check", project=self.project)
        [seen] = [x["agrees_with"]["seen"] for x in self.pairs()]
        self.write("policy/lending.md", self.DOCUMENTS["policy/lending.md"].replace("Only librarians can delete a member account.", "Librarians alone can delete an account of a member."))
        self.job("results.check", project=self.project)
        self.assertIn("not wait for an answer", self.job("review.agree", state="failed", project=self.project, reason="x", pairs=[seen])["error"])

    def test_the_list_and_one_piece_are_those_of_the_console(self):
        for given, words in (({}, ()), ({"kind": ["comparison"], "language": ["ar"]}, ("--kind", "comparison", "--language", "ar")), ({"text": "--limit 3", "state": ["all"]}, ("--text=--limit 3", "--state", "all")),
                             ({"document": ["policy/lending.md"], "skip": 1, "limit": 2, "source": ["policy"], "around": self.of("conflict")}, ("--document", "policy/lending.md", "--skip", "1", "--limit", "2", "--source", "policy", "--around", self.of("conflict"))),
                             ({"severity": ["Medium"], "owner": ["docs"]}, ("--severity", "Medium", "--owner", "docs"))):
            with self.subTest(given):
                self.assertEqual(self.ask("review.list", project=self.project, **given)["result"], self.search(*words))
        for item in self.search("--limit", "50")["items"]:
            self.assertEqual(self.looked(item["id"]), self.show(item["id"], actor="Rana"))

    def test_nothing_is_recorded_without_a_reason_or_a_name(self):
        ident, before = self.of("conflict"), self.last()
        for reason in ("", "   "):
            self.assertIn("reason", self.do("dismiss", ident, state="failed", reason=reason)["error"])
        self.assertIn("reason", self.call("/api/start/review.dismiss", project=self.project, id=ident)["error"])
        self.home.set(person="")
        for name, given in (("dismiss", {}), ("accept", {}), ("decide", {"verdict": "supported"}), ("classify", {"as": "example"}), ("triage", {"status": "triaged"}), ("withdraw", {}), ("remove", {})):
            self.assertIn("say who you are first", self.do(name, ident, state="failed", **given)["error"])
        self.assertEqual(self.last(), before)

    def test_only_what_the_program_knows(self):
        ident = self.of("finding")
        for name, given, told in (("decide", {"verdict": "right"}, "verdict"), ("classify", {"as": "unclassified"}, "as"), ("triage", {"status": "closed"}, "status"), ("triage", {"owner": "Rana"}, "owner"), ("dismiss", {"actor": "Kim"}, "actor")):
            with self.subTest(name, given=given):
                self.assertIn(told, self.call(f"/api/start/review.{name}", project=self.project, id=ident, reason="x", **given)["error"])
        for day in ("tomorrow", "2027-7-1", "2099-01-01T00:00:00Z", "--json"):
            self.assertIn("no day such as", self.do("triage", ident, state="failed", status="accepted", until=day)["error"])
        self.assertIn("is no name", self.do("dismiss", "--json", state="failed")["error"])

    def test_a_decision_about_an_older_state(self):
        ident = self.of("conflict")
        seen = self.looked(ident)["seen"]
        self.cli("review", "accept", self.config, ident, "--reason", "Same thing", "--actor", "kim")
        before = self.last()
        self.assertIn("changed since you looked at it, by kim", self.do("dismiss", ident, state="failed", seen=seen)["error"])
        self.assertEqual(self.last(), before)
        self.do("dismiss", ident, seen=self.looked(ident)["seen"])

    def test_the_same_decision_twice_at_once(self):
        ident = self.of("finding")
        given = dict(project=self.project, id=ident, status="triaged", reason="Seen", seen=self.looked(ident)["seen"])
        jobs = [self.call("/api/start/review.triage", **given)["job"] for _ in range(3)]
        until, told = time.monotonic() + 30, []
        while len(told) < 3 and time.monotonic() < until:
            told = [x["state"] for j in jobs for x in [json.loads(self.send("GET", f"/api/jobs/{j}")[2])] if x["state"] not in ("waiting", "running")]
        self.assertEqual(sorted(told), ["done", "failed", "failed"])
        self.assertEqual(len([x for x in self.looked(ident)["history"] if x["person"] and x["about"] == "finding"]), 1)

    def test_the_history_of_one_second(self):
        """The page takes the newest step to say who was faster. Times are whole seconds, and the order inside of one is the order in which it happened."""
        ident, said = self.without(EN), []
        with patch("kazproof.storage.store.utc_text", lambda moment: "2027-07-02T00:00:00Z"):
            for path, what in (("settings.toml", "retention.days"), ("notes.md", "Letters lie in a box."), ("settings.toml", "retention.days"), ("notes.md", "Letters lie in a box.")):
                for name, given in (("link", {"source": "product", "path": path, "way": "key" if path == "settings.toml" else "quote", "what": what}), ("unlink", {})):
                    said.append(f"{name} {len(said)}")
                    self.do(name, ident, reason=said[-1], **given)
        told = [x for x in self.looked(ident)["history"] if x["person"]]
        self.assertEqual({x["at"] for x in told}, {"2027-07-02T00:00:00Z"})
        self.assertEqual([x["reason"] for x in told], said[::-1])

    def test_checking_again_takes_decisions_into_account(self):
        self.do("accept", self.of("conflict"))
        self.assertEqual([x["reason"] for x in self.ask("review.list", project=self.project)["diagnostics"]], ["outdated"])
        self.write("help/en/loans.md", "# Loans\n")
        self.job("review.check", project=self.project)
        self.assertEqual(self.ask("review.list", project=self.project)["diagnostics"], [])
        self.assertEqual(self.search("--kind", "finding", "--text", "within")["found"], 1)  # The accepted pair is judged now, and the changed file was not read.


class TextTests(unittest.TestCase):
    def test_every_value_of_the_program_has_a_word(self):
        """The page puts these names together, so no other test would find one that is missing."""
        wanted = {"kind": searching.KINDS, "relation": comparing.WORK, "stage": searching.STATES, "status": r.STATUSES, "severity": r.SEVERITIES, "owner": r.OWNERS, "question": r.QUESTIONS, "verdict": VALUES["verdict"],
                  "side": ("statement", "governing", "first", "also", "evidence", "aside", "page", "pair"), "sure": ("rule", "person", "earlier", "open"), "done": ("open", "accepted", "dismissed", "closed"), "sort": (*showing.SORTS, "unclassified"),
                  "why": (*comparing.WORK, *(x for x in searching.KINDS if x not in ("finding", "comparison")), "same", "pages", "evidence", "contradicted", "settled"), "settles": (*searching.KINDS, "alone"), "filter": searching.FACETS, "approval": ("approved", "draft"),
                  "say": (*showing.VERDICTS, *showing.SORTS, *showing.TRIAGE, "assign", "accept", "dismiss", "withdraw", "remove"), "effect": (*showing.VERDICTS, *showing.SORTS, *showing.TRIAGE, "assign", "accept", "dismiss", "withdraw", "remove"), "number": ("finding", "comparison", "other")}
        for group, names in wanted.items():
            self.assertEqual([x for x in names if f"review.{group}.{x}" not in TEXTS["en"]], [], group)
        listed = re.search(r"const ASPECTS = new Set\(\[(.*?)\]\)", PAGE, re.S)[1]
        aspects = set(re.findall(r'"(\w+)"', listed))
        self.assertEqual({k.removeprefix("review.aspect.") for k in TEXTS["en"] if k.startswith("review.aspect.")}, aspects | {"other"})
        self.assertLessEqual(set(VALUES["difference"]), aspects)

    def test_no_text_is_left_over(self):
        groups = set(re.findall(r"`review\.([\w.]+?)\.\$\{", PAGE))
        left = [k for k in TEXTS["en"] if f'"{k}"' not in PAGE and k.split(".")[1] not in groups]
        self.assertEqual(left, [])


@unittest.skipUnless(CHROME, "no browser")
class PageTests(ReviewCase):
    def setUp(self):
        super().setUp()
        self.addCleanup(self.quiet)
        self.page = Browser()
        self.addCleanup(self.page.__exit__, None, None, None)

    def quiet(self) -> None:
        """A page that was left may still have asked something. The folder can go when nobody reads the store any more."""
        until = time.monotonic() + 20
        while any("process_request_thread" in x.name for x in threading.enumerate()) and time.monotonic() < until:
            time.sleep(0.05)

    def open(self, rest: str = "", language: str = "en") -> None:
        self.home.set(language=language)
        self.page.open("about:blank")
        self.page.open(self.address(f"/project/{self.project}/review{rest}"))
        self.ready()

    def ready(self, code: str = "true") -> None:
        self.page.wait(f"!!(document.body.dataset.ready && !document.querySelector('#page[aria-busy], .review-list[aria-busy], .coming') && document.querySelector('.content h1, .content .empty h2') && ({code}))")

    def arrived(self, ident: str) -> None:
        self.ready(f"document.querySelector('.review-number code')?.innerText === {json.dumps(ident)}")

    def at(self) -> str:
        return self.page.js("decodeURIComponent(location.hash)").partition("/review")[2]

    def heading(self) -> str:
        return self.page.text(".content:not(.coming) h1")

    def texts(self) -> list[str]:
        return self.page.js("[...document.querySelectorAll('.review-open')].map(x => x.innerText)")

    def decide(self, name: str, reason: str | None = "Read both", *, button: str = "save.next", language: str = "en") -> None:
        self.page.js("document.querySelectorAll('.review-decide details').forEach(x => x.open = true)")
        self.page.js(f"[...document.querySelectorAll('.review-answer')].find(x => x.querySelector('strong').innerText.includes({json.dumps(say(f'say.{name}', language))})).click()")
        if reason is not None:
            self.page.fill(".review-form textarea[required]", reason)
            self.page.click(".foot button", say(button, language))

    def tearDown(self):
        self.assertEqual(self.page.errors, [])
        self.assertEqual([x for x in self.page.asked if not x.startswith((f"http://127.0.0.1:{self.port}/", "about:", "data:", "blob:"))], [])

    def test_statements_that_seem_to_agree_are_compared_page_by_page(self):
        """The page never says that they say the same, shows both sentences, and confirms nothing that it did not show."""
        things = "Invoices Letters Maps Posters Keys Tickets Receipts Photos Drawings Recordings Coats Umbrellas Newspapers Magazines Contracts Folders Cameras Lamps Bags Toys Puzzles Games Films Notes Stamps Coins Flags Badges".split()
        rules, said = [[f"{x} are kept for {n * times} {unit}." for n, x in enumerate(things, 2)] for times, unit in ((7, "days"), (1, "weeks"))]
        self.write("policy/things.md", "# Things\n\n" + "\n\n".join(rules) + "\n")
        self.write("help/en/things.md", "# Things\n\n" + "\n\n".join([*said[:-1], rules[-1]]) + "\n")
        self.job("results.check", project=self.project)
        whole = self.ask("review.lacking", project=self.project, what="agrees")["result"]
        total, same = whole["total"], whole["same"]
        self.assertTrue(total > 25 and 0 < same < total, whole)
        for language in ("en", "ar"):
            self.open("/evidence/agrees", language)
            page = self.page.text("#page")
            self.assertIn(say("lack.agrees.left", language, count=total), page)
            self.assertNotIn("A document that decides says the same", page)
            pairs = self.page.js("[...document.querySelectorAll('.review-line')].map(x => [...x.querySelectorAll('.review-said')].map(y => y.innerText))")
            self.assertEqual(pairs, [[x["text"], x["agrees_with"]["text"]] for x in whole["statements"][:25]])
            self.assertTrue(self.page.js("[...document.querySelectorAll('.review-said')].every(x => x.querySelector('mark'))"))
            self.assertEqual(self.page.js("[...document.querySelectorAll('.review-agree button')].map(x => x.innerText)"), [say("lack.agrees.these", language, count=25), say("lack.agrees.equal", language, count=same)])
            self.assertTrue(self.page.js("(document.querySelector('.review-agree').compareDocumentPosition([...document.querySelectorAll('.review-line')].at(-1)) & 2) === 2"), "below the pairs")
        self.page.click(".review-line button", say("lack.agrees.not", "ar"))
        self.page.wait("!!document.querySelector('dialog textarea')")
        self.assertIn(whole["statements"][0]["agrees_with"]["text"], self.page.text("dialog"))
        self.page.fill("dialog textarea", "Another room")
        self.page.click("dialog button.primary")
        self.ready(f"document.querySelector('.review-agree .muted').innerText === {json.dumps(say('lack.agrees.left', 'ar', count=total - 1))}")
        shown = [x["agrees_with"]["comparison"] for x in self.ask("review.lacking", project=self.project, what="agrees")["result"]["statements"]]
        self.page.click(".review-agree button.primary")
        self.page.wait("!!document.querySelector('dialog textarea')")
        self.assertIn("25", self.page.text("dialog"))
        self.page.fill("dialog textarea", "Compared all")
        self.page.click("dialog button.primary")
        self.ready(f"document.querySelector('.review-agree .muted').innerText === {json.dumps(say('lack.agrees.left', 'ar', count=total - 26))}")
        with Store.open(load_project(self.config).state, readonly=True) as store:
            self.assertEqual([store.get(x).status for x in shown], ["accepted"] * 25 + ["open"] * (len(shown) - 25))
        self.page.click(".review-agree button.primary")  # The next page, where the reason stands already.
        self.page.wait("document.querySelector('dialog textarea')?.value === 'Compared all'")

    def test_which_of_two_languages_is_right(self):
        """Only if a document that decides speaks of what differs. A page that is missing is no such question."""
        self.write("help/en/return.md", "# Return\n\nA book is returned within 14 days.\n\nA lost card costs 5 EUR.\n")
        self.write("help/ar/return.md", "# الإرجاع\n\nيُعاد الكتاب خلال 21 يومًا.\n\nتكلف البطاقة المفقودة 9 يورو.\n")
        self.config.write_text(self.config.read_text(encoding="utf-8") + '\n[[translations]]\nid = "help"\nsource = "help"\npages = [{from = "en/{page}.md", to = "ar/{page}.md"}]\n', encoding="utf-8")
        self.job("results.check", project=self.project)
        found = {}
        for item in self.ask("review.list", project=self.project, kind=["finding"], limit=50)["result"]["items"]:
            if item["question"] == "translation" and ("return.md" in item["path"] or "records.md" in item["path"]):
                found["missing" if "records" in item["path"] else "settled" if "14 days" in item["text"] else "unknown"] = item["id"]
        self.assertEqual(set(found), {"missing", "settled", "unknown"})
        for language in ("en", "ar"):
            shown = {}
            for name, ident in found.items():
                self.open(f"/finding/{ident}", language)
                shown[name] = self.page.text("#page")
            for name, texts in (("settled", ("right.one", "right.correct", "right.fits", "right.differs")), ("unknown", ("right.unknown",)), ("missing", ())):
                for text in ("right.one", "right.correct", "right.fits", "right.differs", "right.unknown", "right.neither", "right.look"):
                    self.assertEqual(say(text, language) in shown[name], text in texts, (name, text, language))
            self.assertIn("help/en/return.md", shown["settled"].partition(say("right.correct", language))[2])
        pair = self.looked(found["settled"])["decision"]
        self.open(f"/decision/{pair}")
        self.assertIn(say("settles.every", count=2), self.page.text("#page"))  # An answer about both pages says how much it answers.
        self.open(f"/finding/{found['settled']}")
        self.assertNotIn(say("settles.every", count=2), self.page.text("#page"))
        self.decide("supported", "Another rule holds for the Arabic branch", button="save.stay")
        self.ready("document.querySelector('.review-note')")
        self.assertEqual([self.looked(found[x])["state"] for x in ("settled", "unknown")], ["corrected", "waiting"], "the other difference of this page has no answer yet")
        self.assertEqual(self.page.errors, [])

    def test_the_list_with_its_filters(self):
        self.open()
        self.assertEqual(len(self.texts()), self.search()["found"])
        self.assertIn(say("waiting", count=7), self.page.text("[role=status].muted"))
        self.page.fill(".filters select", "comparison")
        self.ready("document.querySelectorAll('.review-open').length === 4")
        self.assertEqual(self.at(), "/list/kind=comparison")
        self.page.fill(".filters input[type=search]", "librarians delete")
        self.ready("document.querySelectorAll('.review-open').length === 1")
        self.assertEqual(self.page.js("document.activeElement.type"), "search")  # The focus stays where somebody types.
        self.assertEqual(self.texts(), ["Only librarians can delete a member account."])
        self.page.click(".review-open")
        self.ready("document.querySelector('.review-side')")
        self.assertIn("1 of 1", self.page.text(".review-way"))
        self.page.js("history.back()")
        self.ready("document.querySelectorAll('.review-open').length === 1")
        self.assertEqual((self.page.js("document.querySelector('.filters select').value"), self.page.js("document.querySelector('.filters input').value")), ("comparison", "librarians delete"))
        self.page.fill(".filters input[type=search]", "no such words")
        self.ready("document.querySelector('.empty')")
        self.assertIn(say("nofit"), self.page.text(".empty"))
        self.page.click(".empty button")
        self.ready("document.querySelectorAll('.review-open').length === 7")
        self.assertEqual(self.at(), "")

    def test_a_place_in_a_word_file(self):
        """The file and the paragraph, as somebody finds them, and the exact place for whoever needs it."""
        path = self.base / "help/en/seats.docx"
        path.write_bytes(docx(par(run("Seats")) + par(run("A book is returned within 25 days."))))
        for name in ("extract", "compare", "audit"):
            self.cli(name, self.config, code=None)
        found = [x["id"] for x in self.search("--state", "all", "--limit", "200")["items"] if "seats.docx" in x["place"]]
        self.assertTrue(found)
        for language, words, exact in (("en", "help/en/seats.docx, paragraph 2", "Exact place"), ("ar", "help/en/seats.docx، الفقرة 2", "الموضع الدقيق")):
            with self.subTest(language):
                self.open(f"/finding/{found[0]}", language)
                self.assertIn(words, self.page.text(".review-side figcaption").replace("\u2068", "").replace("\u2069", ""))
                self.assertEqual(self.page.js("document.querySelector('.review-side .review-place').title"), "help/en/seats.docx word/document.xml /body/p[2]")
                self.assertIn(exact, self.page.text(".review-side"))
                self.assertEqual(self.page.errors, [])
                if out := os.environ.get("SHOTS"):
                    self.page.picture(f"{out}/word-{language}.png")

    def test_the_program_speaks_arabic_there(self):
        """Why a decision is not possible, once in Arabic and then in English, what the program wrote into the history, and a day that stays whole on a narrow screen."""
        self.open(f"/finding/{self.of('finding').partition(':')[2]}", "ar")
        self.page.js("document.querySelectorAll('.content details').forEach(x => x.open = true)")
        told = self.page.js("[...document.querySelectorAll('.review-decide li')].map(x => x.innerText)")
        (barred,) = [x for x in told if "found that" in x]
        self.assertIn("لم يقارن أحد", barred)
        self.assertNotRegex(self.page.text(".review-decide"), r"occ:[\w-]+")
        self.assertNotIn(say("words", "ar"), self.page.text(".review-decide"))  # That only English words follow would be wrong here.
        self.assertIn("سُجّلت محتويات", self.page.text(".review-past"))
        self.assertNotIn("Recorded claims.toml", self.page.text(".review-past"))
        self.open("", "ar")
        self.page.size(400)
        self.assertEqual(self.page.js("document.querySelector('.content [role=status] .k-whole').innerText"), "2027-07-02")

    def test_what_an_earlier_audit_brought(self):
        """She found it, not this person and not this program, and she named what she found, where, and why one of them does not count."""
        rows = {"claims": [{"id": f"W-{n}", "doc": "en/shelves.md", "lang": "en", "line": 5, "claim": said, "verdict": "FALSE", "evidence": [f"policy:lending.md:{n}"]} for n, said in ((3, "A chair costs 9 EUR."), (5, "A lamp costs 4 EUR."))],
                "findings": [{"id": f"X-{n}", "claim_id": f"W-{n}", "severity": "Medium", "fix_in": "docs", "topic": topic, "actual": found} for n, topic, found in ((3, "What a chair costs", "A chair costs 7 EUR."), (5, "What a lamp costs", "A lamp costs 3 EUR."))],
                "withdrawn": [{"id": "X-5", "reason": "The lamp was on sale that day."}]}
        for name, found in rows.items():
            self.write(f"earlier/{name}.jsonl", "".join(json.dumps(x) + "\n" for x in found))
        self.write("earlier/coverage.csv", "doc,lang,status,review_range\nen/shelves.md,en,CHECKED,1-9\n")
        self.cli("import", self.config, self.base / "earlier", "--name", "winter", "--actor", "Rana")
        found = {x["text"]: x["id"] for x in self.search("--state", "all", "--kind", "finding", "--limit", "50")["items"] if x["earlier"]}
        self.assertEqual(sorted(found), ["What a chair costs", "What a lamp costs"])
        for language, name in (("en", "What a chair costs"), ("ar", "What a chair costs")):
            with self.subTest(language):
                self.open("/list/text=chair", language)
                self.assertIn(say("earlieraudit", language), self.page.text(".review-line"))
                self.assertIn({"en": "Judged for the day 2", "ar": "التقييم على أساس يوم "}[language], self.page.text("#page"))  # Not the day on which somebody checked.
                self.open(f"/finding/{found[name]}", language)
                told = self.page.text(".content")
                for part in ("A chair costs 9 EUR.", "A chair costs 7 EUR.", {"en": "policy:lending.md, line 3", "ar": "policy:lending.md، السطر 3"}[language], say("side.earlier", language), say("earlier.unverified", language), say("why.earlier.unread", language)):
                    self.assertIn(part, told)
                for part in (say("noevidence", language), say("type.contradicted", language), say("why.contradicted", language)):
                    self.assertNotIn(part, told.partition(say("history", language, count=3))[0])
                self.assertNotIn("Not stated", told)
                self.assertIn(say("past.earlier", language, audit="winter"), self.page.text(".review-past"))
                self.assertIn(say("past.brought", language, person="Rana"), self.page.text(".review-past"))
        self.open(f"/finding/{found['What a lamp costs']}")
        self.page.js("document.querySelectorAll('details').forEach(x => { x.open = true; })")
        self.assertIn(f"Judged for the day\n{self.looked(found['What a lamp costs'])['evaluated'][:10]}", self.page.text(".content"))  # Not the day on which somebody checked.
        self.assertIn("The lamp was on sale that day.", self.page.text(".review-note"))
        self.assertIn(say("why.takenback"), self.page.text(".content"))
        self.assertIn("A lamp costs 3 EUR.", self.page.text(".review-sides"))

    def test_one_piece_with_both_sides_in_two_languages(self):
        self.open(f"/comparison/{self.of('unclear', '--language', 'ar')}")
        self.assertEqual(self.heading(), say("relation.unclear"))
        sides = self.page.js("[...document.querySelectorAll('.review-side')].map(x => [x.querySelector('.review-said').innerText, getComputedStyle(x.querySelector('.review-said')).direction, x.querySelector('blockquote').lang, x.querySelector('mark').innerText, getComputedStyle(x.querySelector('mark')).textDecorationLine])")
        self.assertEqual(sides, [[AR, "rtl", "ar", "30 يومًا", "underline"], ["A book is returned within 21 days.", "ltr", "en", "21 days", "underline"]])
        one, other = self.page.js("[...document.querySelectorAll('.review-side')].map(x => { const b = x.getBoundingClientRect(); return [b.x, b.y, b.width] })")
        self.assertEqual(one[1], other[1])
        self.assertLess(one[0], other[0])
        for word in ("policy/lending.md, line 3", "approved", "Board", say("side.governing"), say("why.unclear"), "at most 21 days"):
            self.assertIn(word, self.page.text("#page"))
        self.page.size(400)
        one, other = self.page.js("[...document.querySelectorAll('.review-side')].map(x => { const b = x.getBoundingClientRect(); return [b.x, b.y, b.width] })")
        self.assertEqual(one[0], other[0])
        self.assertLess(one[1], other[1])
        self.assertLessEqual(self.page.js("document.documentElement.scrollWidth"), 400)
        self.open(f"/comparison/{self.of('conflict')}", "ar")
        self.assertEqual((self.heading(), self.page.js("getComputedStyle(document.querySelector('.review-said')).direction")), ("تعارض محتمل", "ltr"))  # Only rules have looked, so it is no fact.
        self.assertLessEqual(self.page.js("document.documentElement.scrollWidth"), 400)

    def test_words_of_a_document_are_only_text(self):
        hostile = "\u202eoops <b>x</b>\u202c <img src=x onerror=\"document.title='broken'\">"
        self.say("dismiss", self.of("unclear", "--text", "characters"), reason=hostile, actor="\u202e<i>kim</i>")
        for rest in ("", "/list/state=all", f"/comparison/{self.of('unclear', '--state', 'all', '--text', 'characters')}", f"/statement/{self.of('unclassified')}"):
            self.open(rest)
            self.assertEqual(self.page.js("[...document.querySelectorAll('main img, main script, main b, main i')].length"), 0, rest)
            self.assertNotIn("broken", self.page.js("document.title"))
        self.open(f"/comparison/{self.of('unclear', '--state', 'all', '--text', 'characters')}")
        self.assertEqual(self.page.js("document.querySelector('.review-said').textContent"), MARKED)
        self.assertEqual(self.page.js("document.querySelector('.review-past blockquote').textContent"), hostile)
        self.assertEqual(self.page.js("getComputedStyle(document.querySelector('.review-past blockquote')).unicodeBidi"), "isolate")  # Its marks end with it.
        self.open(f"/statement/{self.of('unclassified')}")
        self.assertIn(SCRIPT, self.page.js("document.querySelector('.review-around:last-of-type, .review-around').parentNode.textContent"))

    def test_deciding_goes_on_with_the_next_one(self):
        first, second, third = (x["id"] for x in self.search("--kind", "comparison")["items"][:3])
        self.open(f"/comparison/{first}/kind=comparison")
        self.decide("dismiss", "Two kinds of books")
        self.arrived(second)
        self.assertEqual(self.at(), f"/comparison/{second}/kind=comparison")
        self.assertEqual(self.page.js("document.activeElement.tagName"), "H1")
        self.assertIn(say("saved", decision=say("say.dismiss")), self.page.text("#said"))
        self.assertEqual(self.show(first)["history"][0] | {"at": 0, "id": 0}, {"at": 0, "id": 0, "actor": "Rana", "person": True, "operation": "dismiss", "about": "comparison", "now": {"status": "dismissed"}, "reason": "Two kinds of books"})
        self.page.click("#said a")
        self.arrived(first)
        self.assertIn("Two kinds of books", self.page.text(".review-note"))
        self.decide("accept", "I was wrong", button="save.stay")  # The way back is another decision, and both stay in the history.
        self.ready(f"document.querySelector('.review-note')?.innerText.includes({json.dumps(say('done.accepted'))})")
        self.assertEqual([x["now"] for x in self.show(first)["history"] if x["person"]], [{"status": "accepted"}, {"status": "dismissed"}])
        self.open(f"/comparison/{third}/kind=comparison")
        self.assertIn("Two kinds of books", (self.decide("dismiss", None), self.page.text(".review-form"))[1])

    def test_the_last_one_leads_to_a_list_that_tells_what_is_open(self):
        for item in self.search("--limit", "50")["items"]:
            if item["kind"] != "finding":
                self.say({"undecided": "decide", "comparison": "dismiss", "unclassified": "classify"}[item["kind"]], item["id"], *{"undecided": ("--verdict", "supported"), "unclassified": ("--as", "narrative")}.get(item["kind"], ()))
        self.cli("watch", self.config, "--no-snapshot", code=None)
        self.open(f"/finding/{self.of('finding')}")
        self.decide("confirm", "It is wrong")
        self.ready("document.querySelector('.empty')")
        for name in ("none", "none.about", "open.confirmed", "open.unlinked"):
            self.assertIn(say(name), self.page.text("#page"))

    def test_evidence_is_named_and_removed_with_the_mouse(self):
        ident = self.without(EN)
        for language in ("en", "ar"):
            with self.subTest(language):
                self.open(f"/statement/{ident}", language)
                self.page.click(".review-evidence button", say("link.add", language))
                self.page.click(".review-form a, .review-form button", "settings.toml")
                self.page.wait("!!document.querySelector('.review-parts input[type=radio]')")
                self.page.fill(".review-form textarea", "Read it")
                self.page.click(".review-form button", say("link.save", language))
                self.page.wait(f"document.querySelector('.content').innerText.includes({json.dumps(say('link.part.missing', language))})")  # No place is chosen, so nothing was sent.
                self.assertEqual(self.looked(ident)["links"], [])
                self.page.js("document.querySelector('.review-parts input[type=radio]').click()")
                self.page.click(".review-form button", say("link.save", language))
                self.page.wait("!!document.querySelector('[data-outlook]')")
                self.assertIn(say("link.unsaid", language), self.page.text(".review-evidence"))  # The name of this setting does not say whether 14 is the most.
                self.page.click(".review-evidence button", say("unlink", language))
                self.page.fill("dialog textarea", "Another place")
                self.page.click("dialog button.primary", say("unlink", language))
                self.page.wait("!document.querySelector('dialog') && !document.querySelector('.review-links') && !!document.querySelector('.review-evidence')")
                self.assertEqual(self.looked(ident)["links"], [])
                self.assertIn(say("linked.none", language), self.page.text(".review-past"))

    def test_the_chosen_place_counts_and_not_its_words(self):
        """A person points at one row of the list. That its words stand somewhere else too must not turn the choice down."""
        ident = self.without(EN)
        self.write("product/rules.md", "# Rules\n\nKept for 14 days.\n\nReturned later.\n\nKept for 14 days.\n")
        self.write("product/limits.py", "import functools\n\nDAYS = 14\n\n\n@functools.cache\ndef kept(days=DAYS):\n    return days\n")
        self.cli("audit", self.config, code=None)
        for language in ("en", "ar"):
            for path, row, place in (("rules.md", 3, "product/rules.md:7"), ("rules.md", 2, "product/rules.md Returned later."), ("limits.py", 0, "product/limits.py DAYS"), ("limits.py", 1, "product/limits.py kept")):
                with self.subTest(language, path=path, row=row):
                    self.open(f"/statement/{ident}", language)
                    self.page.click(".review-evidence button", say("link.add", language))
                    self.page.click(".review-form a, .review-form button", path)
                    self.page.wait("!!document.querySelector('.review-parts input[type=radio]')")
                    self.assertNotIn("None", self.page.text(".review-parts"))
                    self.page.js(f"document.querySelectorAll('.review-parts input[type=radio]')[{row}].click()")
                    self.page.fill(".review-form textarea", "Read it")
                    self.page.click(".review-form button", say("link.save", language))
                    self.page.wait("!!document.querySelector('[data-outlook]')")
                    self.assertEqual([x["place"] for x in self.looked(ident)["links"]], [place])
                    self.do("unlink", ident)
        self.write("product/words.docx", docx("".join(par(run(x)) for x in ("Kept for 14 days.", "Returned later.", "Kept for 14 days."))))
        self.cli("audit", self.config, code=None)
        for language in ("en", "ar"):
            with self.subTest("a file without lines", language=language):
                self.open(f"/statement/{ident}", language)
                self.page.click(".review-evidence button", say("link.add", language))
                self.page.click(".review-form a, .review-form button", "words.docx")
                self.page.wait("!!document.querySelector('.review-parts input[type=radio]')")
                self.page.js("document.querySelectorAll('.review-parts input[type=radio]')[2].click()")
                self.page.fill(".review-form textarea", "Read it")
                self.page.click(".review-form button", say("link.save", language))
                self.page.wait("!!document.querySelector('[data-outlook]')")
                self.assertRegex(self.looked(ident)["links"][0]["side"]["at"], r"p\[3\]$")
                self.do("unlink", ident)
        self.open(f"/statement/{ident}", "ar")
        self.page.click(".review-evidence button", say("link.add", "ar"))
        self.page.click(".review-form a, .review-form button", "rules.md")
        self.page.wait("!!document.querySelector('.review-parts input[type=radio]')")
        self.page.js("(() => { const x = [...document.querySelectorAll('.review-form select')].find(x => [...x.options].some(y => y.value === 'quote')); x.value = 'quote'; x.dispatchEvent(new Event('change', { bubbles: true })); })()")
        self.page.js("(() => { [...document.querySelectorAll('.review-form input[maxlength=\"3000\"]')][0].value = 'Kept for 14 days.'; })()")
        self.page.fill(".review-form textarea", "Read it")
        self.page.click(".review-form button", say("link.save", "ar"))
        self.page.wait(f"document.querySelector('.review-form').innerText.includes({json.dumps(say('link.twice', 'ar'))})")  # Somebody who writes the words learns what to do instead.

    def test_somebody_else_named_or_removed_evidence_first(self):
        ident, key = self.without(EN), {"source": "product", "path": "settings.toml", "way": "key", "what": "retention.days"}
        for language in ("en", "ar"):
            with self.subTest(language):
                self.do("link", ident, **key)
                self.open(f"/statement/{ident}", language)
                self.page.click(".review-evidence .row > button:not(.small)", say("link.add", language))
                self.page.click(".review-form a, .review-form button", "notes.md")
                self.page.wait("!!document.querySelector('.review-parts input[type=radio]')")
                self.page.js("document.querySelector('.review-parts input[type=radio]').click()")
                self.page.fill(".review-form textarea", "Long thoughts")
                self.cli("review", "unlink", self.config, ident, "--reason", "Not this one", "--actor", "Kim")
                self.page.click(".review-form button", say("link.save", language))
                self.page.wait(f"document.querySelector('.review-note[role=alert]')?.innerText.includes({json.dumps(say('changed', language))})")
                self.assertIn("Kim", self.page.text(".review-note[role=alert]"))
                self.assertIn("Not this one", self.page.text(".review-note[role=alert]"))
                self.assertEqual(self.looked(ident)["links"], [])
                self.page.click(".review-evidence button", say("link.add", language))  # The page stands on the new state, so the second try counts.
                self.page.click(".review-form a, .review-form button", "notes.md")
                self.page.wait("!!document.querySelector('.review-parts input[type=radio]')")
                self.assertEqual(self.page.js("document.querySelector('.review-form textarea').value"), "Long thoughts")
                self.page.js("document.querySelector('.review-parts input[type=radio]').click()")
                self.page.click(".review-form button", say("link.save", language))
                self.page.wait("!!document.querySelector('[data-outlook]')")
                self.assertEqual([x["place"] for x in self.looked(ident)["links"]], ["product/notes.md Notes"])
                self.cli("review", "unlink", self.config, ident, "--reason", "Not this one either", "--actor", "Kim")
                self.page.click(".review-evidence button.small", say("unlink", language))
                self.page.fill("dialog textarea", "Another place")
                self.page.click("dialog button.primary", say("unlink", language))
                self.page.wait(f"document.querySelector('.review-note[role=alert]')?.innerText.includes('Not this one either')")

    def test_the_answers_are_in_sight(self):
        """Whoever opens a piece sees at once what they can answer. Two buttons at the lower edge show the first answers, until the answers themselves are there."""
        for language in ("en", "ar"):
            for kind in ("conflict", "finding"):
                with self.subTest(language, kind=kind):
                    self.page.size(1280, 720)
                    self.open(f"/{'finding' if kind == 'finding' else 'comparison'}/{self.of(kind)}", language)
                    seen = "[...document.querySelectorAll('.review-answer, .review-quick')].some(x => { const b = x.getBoundingClientRect(); return b.height && b.top >= 0 && b.bottom <= innerHeight && x.contains(document.elementFromPoint(b.x + b.width / 2, b.y + b.height / 2)); })"
                    self.page.wait(seen)
        self.page.click(".review-quick", say("say.confirm", "ar"))
        self.page.wait("document.activeElement?.matches('.review-form textarea')")
        self.assertEqual(self.page.js("document.querySelectorAll('.review-quick:not([hidden])').length"), 0)

    def test_what_is_missing_is_said_and_nothing_is_sent(self):
        ident, before = self.of("finding"), self.last()
        self.open(f"/finding/{ident}")
        self.decide("confirm", "  ")
        self.assertIn(say("reason.missing"), self.page.text(".review-form [role=alert]"))
        self.assertEqual(self.page.js("[document.activeElement.tagName, document.activeElement.getAttribute('aria-invalid')]"), ["TEXTAREA", "true"])
        self.decide("except", "Known")
        self.assertIn(say("until.missing", date=self.show(ident)["until_after"]), self.page.text(".review-form [role=alert]"))
        self.decide("assign", "Hm")
        self.assertIn(say("same"), self.page.text(".review-form [role=alert]"))
        self.assertEqual(self.last(), before)
        self.page.fill(".review-form select", "product")
        self.page.click(".foot button", say("save.stay"))
        self.ready(f"document.querySelector('.content .row').innerText.includes({json.dumps(say('owner.product'))})")
        self.decide("except", None)
        self.page.fill(".review-form input[type=date]", "2099-01-01")
        self.page.fill(".review-form textarea[required]", "Known until the move")
        self.page.click(".foot button", say("save.stay"))
        self.ready(f"document.querySelector('.review-note')?.innerText.includes({json.dumps(say('until', date='2099-01-01'))})")
        shown = self.show(ident)
        self.assertEqual((shown["status"], shown["owner"], shown["until"]), ("accepted", "product", "2099-01-01T00:00:00Z"))
        self.decide("reopen", "Moved earlier", button="save.stay")
        self.ready(f"document.querySelector('.content .row').innerText.includes({json.dumps(say('status.open'))})")
        self.assertEqual(self.show(ident)["status"], "open")

    def test_a_confirmed_finding_leads_to_its_correction(self):
        ident = self.of("finding")
        for language in ("en", "ar"):
            self.open(f"/finding/{ident}", language)
            if language == "en":
                self.assertNotIn(say("goes"), self.page.text(".content"))
                self.decide("confirm", "It is wrong", button="save.stay")
            self.ready(f"document.querySelector('.content').innerText.includes({json.dumps(say('goes.confirmed', language))})")
            self.assertNotIn(say("settles.finding", language), self.page.text(".review-decide"))
        self.page.click(".review-note a", say("goes", "ar"))
        self.page.wait("location.hash.includes('/correct') && !!document.querySelector('.correct h1')")

    def test_the_day_of_the_rules_is_not_the_day_of_the_check(self):
        self.open()
        self.assertIn(say("checked", date=self.ask("review.list", project=self.project)["result"]["evaluated"][:10]), self.page.text("[role=status].muted"))
        self.assertNotIn("checked on", self.page.text("[role=status].muted").lower())

    def test_somebody_else_was_faster(self):
        ident = self.of("conflict")
        self.open(f"/comparison/{ident}")
        self.decide("dismiss", None)
        self.page.fill(".review-form textarea[required]", "My own reason")
        self.say("accept", ident, reason="Kim looked first", actor="kim")
        self.page.click(".foot button", say("save.next"))
        self.ready("document.querySelector('.review-note[role=alert]')")
        told = self.page.text(".review-note")
        for word in (say("changed"), say("changed.about"), "kim", "Kim looked first"):
            self.assertIn(word, told)
        self.assertEqual(self.page.js("document.querySelector('.review-form textarea[required]').value"), "My own reason")  # What somebody wrote is not lost.
        self.assertEqual(self.show(ident)["status"], "accepted")
        self.page.click(".foot button", say("save.stay"))
        self.ready(f"document.querySelector('.review-note')?.innerText.includes({json.dumps(say('done.dismissed'))})")
        self.assertEqual([(x["actor"], x["now"]["status"]) for x in self.show(ident)["history"] if x["person"]], [("Rana", "dismissed"), ("kim", "accepted")])

    def test_two_clicks_are_one_decision(self):
        ident = self.of("conflict")
        self.open(f"/comparison/{ident}")
        self.decide("dismiss", None)
        self.page.fill(".review-form textarea[required]", "Once")
        self.page.js("(() => { const x = document.querySelector('.foot .primary:not([hidden])'); x.click(); x.click(); document.querySelector('.review-form').requestSubmit(); })()")
        self.ready(f"!decodeURIComponent(location.hash).includes({json.dumps(ident)})")
        self.assertEqual(len([x for x in self.show(ident)["history"] if x["person"]]), 1)
        self.assertEqual(len([x for x in self.page.asked if x.endswith("/api/start/review.dismiss")]), 1)

    def test_the_name_is_asked_once(self):
        self.home.set(person="")
        ident = self.of("conflict")
        self.open(f"/comparison/{ident}")
        self.decide("dismiss")
        self.page.wait("!!document.querySelector('dialog[open]')")
        self.page.click("dialog button", say("cancel"))
        self.assertEqual(self.show(ident)["status"], "open")
        self.page.click(".foot button", say("save.next"))
        self.page.fill("dialog input", "Sami")
        self.page.click("dialog button", say("name.save"))
        self.ready(f"!decodeURIComponent(location.hash).includes({json.dumps(ident)})")
        self.assertEqual((self.show(ident)["history"][0]["actor"], self.home.person), ("Sami", "Sami"))
        self.open(f"/comparison/{self.of('unclear')}")
        self.decide("dismiss")
        self.page.wait("document.querySelector('#said')?.innerText")
        self.assertFalse(self.page.js("!!document.querySelector('dialog[open]')"))

    def test_only_what_is_possible_is_offered(self):
        ident = self.of("finding")
        self.open(f"/finding/{ident}")
        shown = self.looked(ident)
        self.assertEqual(self.page.js("document.querySelectorAll('.review-answer').length"), len(shown["answers"]))
        self.page.js("document.querySelectorAll('.review-decide details').forEach(x => x.open = true)")
        self.assertIn("nobody has looked at the evidence", self.page.text(".review-decide"))
        self.assertIn(say("say.withdraw"), self.page.text(".review-decide"))
        self.assertEqual(self.page.text(".review-number code"), ident)

    def test_what_is_gone_or_replaced(self):
        old = self.of("conflict")
        self.write("policy/lending.md", "# Lending\n\nWelcome.\n")
        self.write("policy/rules.md", "# Rules\n\nA book is returned within 25 days.\n")
        self.cli("watch", self.config, code=None)
        self.open(f"/comparison/{old}")
        self.assertIn(say("replaced"), self.page.text(".review-note"))
        self.assertEqual(self.page.js("document.querySelectorAll('.review-answer').length"), 0)
        self.page.click(".review-note a")
        self.ready("document.querySelector('.review-answer')")
        self.assertNotIn(old, self.at())
        for rest in ("/finding/finding:000000000000000000000000", "/finding/nothing", "/statement/..%2F..", "/comparison/%3Cimg%3E", "/nothing/x"):
            self.open(rest)
            self.assertIn(say("gone"), self.page.text("#page"), rest)
            self.assertEqual(self.page.js("document.querySelectorAll('#page h1').length"), 1, rest)
        self.page.click(".empty a")
        self.ready("document.querySelector('.review-open')")

    def test_an_answer_that_came_before_is_no_dead_end(self):
        """Somebody confirmed a difference in another window, and the program refuses an answer until it knows what follows. The way there stands beside the refusal, and what was written stays."""
        for language in ("en", "ar"):
            ident = self.of("finding")
            self.open(f"/finding/{ident}", language)
            self.say(*(("accept", self.of("conflict")) if language == "en" else ("accept", self.of("unclear"))))
            self.decide("insufficient", "Seen both", language=language)
            self.page.wait(f"document.querySelector('.review-form [role=alert]')?.innerText.includes({json.dumps(say('notsaved.first', language))})")
            self.assertNotIn("kazproof", self.page.text(".review-form [role=alert]").replace("KazProof", ""))
            self.page.click(".review-form [role=alert] button", say("again", language))
            self.ready("document.querySelector('.review-form textarea[required]')?.value === 'Seen both' && !document.querySelector('.review-form [role=alert] *')")
            self.assertEqual(self.page.errors, [])

    def test_a_check_is_needed_before_some_decisions(self):
        self.say("accept", self.of("conflict"))
        self.open(f"/decision/{self.of('undecided')}")
        self.assertEqual(self.page.js("document.querySelectorAll('.review-answer').length"), 0)
        told = self.page.text(".review-decide")
        self.assertIn(say("blocked"), told)
        self.assertNotIn(say("noanswers"), told)  # It waits for a decision, so this would be wrong.
        self.page.js("document.querySelector('.review-decide details').open = true")
        self.assertEqual(self.page.text(".review-decide li strong"), ", ".join(say(f"say.{x}") for x in showing.VERDICTS))  # One reason, told once.
        self.page.click(".review-note button", say("again"))
        self.ready("document.querySelectorAll('.review-answer').length === 3")
        self.assertEqual(self.page.js("document.querySelectorAll('.review-note').length"), 0)

    def test_before_the_first_check(self):
        self.write("other/project.toml", self.config.read_text(encoding="utf-8"))
        for name in ("policy", "help", "product"):
            shutil.copytree(self.base / name, self.base / "other" / name)
        self.project = self.known(self.base / "other/project.toml")
        self.open()
        self.assertIn(say("never.about"), self.page.text(".empty"))
        self.cli("init", self.base / "other/project.toml")
        self.open()
        self.assertIn(say("never.about"), self.page.text(".empty"))

    def test_keys(self):
        first, second = (x["id"] for x in self.search()["items"][:2])
        self.open(f"/finding/{first}")
        press = lambda code, key: self.page.js(f"document.activeElement.dispatchEvent(new KeyboardEvent('keydown', {{ key: {json.dumps(key)}, code: {json.dumps(code)}, bubbles: true, cancelable: true }}))")  # noqa: E731
        press("KeyN", "n")
        press("Digit1", "1")
        self.assertEqual((self.at(), self.page.js("document.querySelector('.review-form').hidden")), (f"/finding/{first}", True))  # Off until somebody wants them.
        self.page.js("[...document.querySelectorAll('.tick input')].at(-1).click()")
        self.page.js("document.querySelector('h1').focus()")
        press("Digit1", "1")
        self.assertEqual(self.page.js("[document.querySelector('.review-form').hidden, document.activeElement.tagName]"), [False, "TEXTAREA"])
        press("KeyN", "ى")  # While somebody writes, a letter is a letter.
        self.page.fill(".review-form textarea[required]", "With the keyboard")
        self.assertEqual(self.at(), f"/finding/{first}")
        self.page.js("document.activeElement.dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter', code: 'Enter', ctrlKey: true, bubbles: true, cancelable: true }))")
        self.arrived(second)
        self.assertEqual(self.show(first)["status"], "triaged")
        third = self.search()["around"] or self.search("--around", second)["around"]["after"]
        press("KeyN", "ى")  # The same key on an Arabic keyboard.
        self.arrived(third)
        press("KeyL", "l")
        self.ready("document.querySelector('.review-open')")

    def test_thousands_of_entries(self):
        from dataclasses import replace
        with Store.open(load_project(self.config).state) as store, store.change("test", actor="test") as change:
            finding = next(iter(store.heads("finding")))
            for n in range(3000):
                change.save(replace(finding, id=f"finding:{n:024x}", rev=1, title=f"Mistake {n}", severity=r.SEVERITIES[n % 4]))
        self.open("/list/kind=finding&page=40")
        self.assertIn(say("page", page=40, pages=121), self.page.text(".pages"))
        self.assertEqual(self.page.js("document.querySelectorAll('.review-open').length"), 25)
        began = time.monotonic()
        self.page.fill(".filters label:nth-of-type(4) select", "High")
        self.ready("document.querySelector('.review-line .tag').innerText === 'High'")
        self.assertLess(time.monotonic() - began, 3)
        self.assertEqual(self.at(), "/list/kind=finding&severity=High")
        self.page.click(".pages a")
        self.ready("location.hash.includes('page=2')")
        self.open("/list/kind=finding&page=9999")
        self.assertIn(say("page", page=121, pages=121), self.page.text(".pages"))


@unittest.skipUnless(CHROME, "no browser")
class WholeWayTests(WindowCase, ProjectCase):
    """From statements without evidence to an approval that is not provisional, with the mouse alone."""

    def test_a_confirmed_difference_leads_to_its_correction(self):
        """It is a finding only after a check. The list of the review was empty then, and the corrections too, until somebody found the way there."""
        rule = '[[rules]]\nid = "loans"\nquestion = "obligation"\nwithin = "all"\nauthority = ["policy"]\ntargets = ["help"]\nrequire_approval = false\n'
        for language in ("en", "ar"):
            with self.subTest(language), Browser() as page:
                shutil.rmtree(self.base / ".kazproof", ignore_errors=True)
                self.configure(source_toml("policy", role="obligation"), source_toml("help"), rule)
                self.write("policy/loans.md", "# Loans\n\nReturn a book within 21 days.\n")
                self.write("help/loans.md", "# Loans\n\nReturn a book within 30 days.\n")
                self.home.set(person="Rana", language=language)
                project, t = self.known(), json.loads((server.WEB / f"texts/review.{language}.json").read_text(encoding="utf-8"))
                self.job("results.check", project=project)
                item, = self.ask("review.list", project=project)["result"]["items"]
                page.open(self.address(f"/project/{project}/review/comparison/{item['id']}"))
                page.wait("!!document.querySelector('.review-answers button')")
                page.js("document.querySelector('.review-answers button').click()")
                page.fill(".review-decide textarea", "Both are about the same books")
                page.click("button", t["review.save.next"])
                page.wait(f"document.querySelector('#page').innerText.includes({json.dumps(t['review.none.next'])})")
                self.assertEqual(self.ask("correct.list", project=project)["proposals"], [])
                page.click("#page button.primary", t["review.none.go"])
                page.wait(f"location.hash === '#/project/{project}/correct' && document.querySelector('#page').innerText.includes('Return a book within 30 days.')", 60)
                self.assertEqual(len(self.ask("correct.list", project=project)["proposals"]), 1)
                self.assertEqual(page.errors, [])

    def test_a_page_that_cannot_open_names_no_command(self):
        """The frame shows the sentence of the program itself then, and it told people to type something."""
        self.configure(source_toml("help"))
        self.write("help/guide.md", "# Records\n\nRecords are kept for at most 14 days.\n")
        project = self.known()
        self.job("results.check", project=project)
        with patch.object(database, "VERSION", database.VERSION + 1), Browser() as page:  # The data of an older version.
            self.assertIn("needs kazproof workspace upgrade", self.ask("review.list", ok=False, project=project)["error"])
            for language, said in (("en", "needs “Convert the data” on the page “Care of the project”"), ("ar", next(v for k, v in REFUSALS.items() if "needs kazproof workspace upgrade" in k).partition("{")[0])):
                self.home.set(person="Rana", language=language)
                for name in ("review", "correct", "reports"):  # Reports said that nothing was checked yet, and asked for a check that is refused as well.
                    page.open(self.address(f"/project/{project}/{name}"))
                    page.wait("document.body.dataset.ready && !!document.querySelector('#page .state[data-tone=error]')")
                    self.assertIn(said, page.text("#page"))
                    self.assertNotIn("kazproof workspace", page.text("#page"))

    def test_a_check_becomes_complete_in_the_window(self):
        text = {x: {y: json.loads((server.WEB / "texts" / f"{y}.{x}.json").read_text(encoding="utf-8")) for y in ("results", "approve", "review")} for x in ("en", "ar")}
        for language in ("en", "ar"):
            with self.subTest(language), Browser() as page:
                shutil.rmtree(self.base / ".kazproof", ignore_errors=True)
                t = text[language]
                self.write("help/guide.md", "# Records\n\nRecords are kept for at most 14 days.\n\nYou can export 400 rows.\n")
                self.write("product/settings.toml", "[retention]\ndays = 14\n[export]\nrows = 400\n")
                self.configure(source_toml("help"), source_toml("product", role="behavior"), rules="\n[judge]\nenabled = false\n")  # A person does everything here, and no AI.
                self.cli("init", self.config)
                self.home.set(person="Rana", language=language)
                project = self.known()
                overview = self.address(f"/project/{project}")

                def shows(words: str) -> None:
                    page.wait(f"!!document.body.dataset.ready && !document.querySelector('.coming') && document.querySelector('#page').innerText.includes({json.dumps(words)})", 60)

                page.open(overview)
                shows(t["results"]["results.now.never"])
                page.click(".content button.primary", t["results"]["results.check"])
                shows(t["results"]["results.incomplete.unlinked"].replace("{count}", "2"))
                self.assertEqual(page.js("document.querySelectorAll('.content a[href$=\"/review/evidence/evidence\"]').length"), 1)
                self.assertIn(t["results"]["results.step.evidence"], page.text("#page"))  # A report would leave everything as it is.
                page.click(".content button.primary", t["results"]["results.evidence"])
                shows(t["review"]["review.lack.evidence.about"])
                page.click(".review-open")
                for words, key in (("Records are kept for at most 14 days.", "retention.days"), ("You can export 400 rows.", "export.rows")):
                    ident = next(x["occurrence"] for x in self.ask("review.lacking", project=project, what="evidence")["result"]["statements"] if x["text"] == words)
                    page.wait(f"!!document.body.dataset.ready && document.querySelector('.content:not(.coming) .review-number code')?.innerText === '{ident}' && !!document.querySelector('.review-evidence')")
                    page.click(".review-evidence button", t["review"]["review.link.add"])
                    page.wait("[...document.querySelectorAll('.review-form button, .review-form a')].some(x => x.innerText.trim() === 'settings.toml')")
                    page.js("[...document.querySelectorAll('.review-form button, .review-form a')].find(x => x.innerText.trim() === 'settings.toml').click()")
                    page.wait(f"[...document.querySelectorAll('.review-parts label')].some(x => x.innerText.includes('{key}'))")
                    page.js(f"[...document.querySelectorAll('.review-parts label')].find(x => x.innerText.includes('{key}')).click()")
                    if key == "retention.days":
                        page.click(".review-form label", t["review"]["review.limit.maximum"])
                    page.fill(".review-form textarea", "Read it")
                    page.click(".review-form button", t["review"]["review.link.save"])
                    page.wait("!!document.querySelector('[data-outlook]')")
                    self.assertIn(t["review"]["review.outlook.supported"], page.text("[data-outlook]"))
                    page.click(".foot button", t["review"]["review.after"])
                shows(t["review"]["review.lack.evidence.about"])  # Nothing is left to name, so it leads back to the list.
                page.click(".content button", t["review"]["review.again"])
                shows(t["review"]["review.lack.evidence.none"])
                page.open(overview)
                shows(t["results"]["results.now.complete"])
                page.open(self.address(f"/project/{project}/approve/freeze"))
                shows(t["approve"]["approve.freeze.do"])
                page.click(".content button", t["approve"]["approve.freeze.do"])
                shows(t["approve"]["approve.step.approve.do"])
                page.click(".content button", t["approve"]["approve.step.approve.do"])
                shows(t["approve"]["approve.approve.do"])
                page.fill(".care-form input[type=text]", "Omar")
                page.click(".content button.primary", t["approve"]["approve.approve.do"])
                shows(t["approve"]["approve.standing.current"])
                self.assertEqual([(x["label"], x["standing"], x["left_open"]) for x in self.ask("approve.list", project=project)["result"]["baselines"] if x["approved_by"]], [("clean", "current", [])])
                self.assertEqual(page.errors, [])


    def test_evidence_that_shows_too_little_is_said_with_the_way_to_it(self):
        """Nothing waits in Review then, and the check stays incomplete. Each page has to name the reason and lead to it."""
        self.write("help/guide.md", "# Records\n\nYou can export 400 rows.\n")
        self.write("product/notes.md", "# Notes\n\nThe archive is old.\n")
        self.configure(source_toml("help"), source_toml("product", role="behavior"), rules="\n[judge]\nenabled = false\n")  # With an AI, that comes first.
        self.cli("init", self.config)
        self.home.set(person="Rana")
        project = self.known()
        self.job("results.check", project=project)
        ident = self.ask("review.lacking", project=project, what="evidence")["result"]["statements"][0]["occurrence"]
        self.job("review.link", project=project, id=ident, source="product", path="notes.md", way="quote", what="The archive is old.", reason="Read it")
        self.job("review.check", project=project)
        told = self.ask("review.lacking", project=project, what="proof")["result"]
        self.assertEqual([x["occurrence"] for x in told["statements"]], [ident])
        with Browser() as page:
            for language in ("en", "ar"):
                with self.subTest(language):
                    self.home.set(language=language)
                    results = json.loads((server.WEB / "texts" / f"results.{language}.json").read_text(encoding="utf-8"))
                    ready = "!!document.body.dataset.ready && !document.querySelector('.coming')"
                    page.open(self.address(f"/project/{project}"))
                    page.wait(f"{ready} && !!document.querySelector('.content a[href$=\"/review/evidence/proof\"]')")
                    self.assertIn(results["results.incomplete.unproven"].replace("{count}", "1"), page.text("#page"))
                    page.click(".content button.primary", results["results.evidence"])
                    page.wait(f"{ready} && !!document.querySelector('.review-open')")
                    self.assertEqual(page.text("h1"), say("lack.proof", language))
                    page.open(self.address(f"/project/{project}/review"))
                    page.wait(f"{ready} && !!document.querySelector('.content a[href$=\"/review/evidence/proof\"]')")
                    self.assertIn(say("open.unproven", language), page.text("#page"))


@unittest.skipUnless(CHROME, "no browser")
class SuggestionTests(WindowCase, AssistCase):
    def test_a_suggestion_is_no_decision(self):
        self.permit()
        self.assist(fake=Fake(quoting("supported")))
        self.home.set(person="Rana")
        project = self.known()
        ident = self.ask("review.list", project=project, kind=["undecided"])["result"]["items"][0]["id"]
        with Browser() as page:
            page.open(self.address(f"/project/{project}/review/decision/{ident}"))
            page.wait("!!document.querySelector('.review-suggested')")
            told = page.text(".review-suggested")
            for word in (say("suggestion"), say("suggestion.about"), say("verdict.supported"), "The passage says so."):
                self.assertIn(word, told)
            self.assertEqual(page.js("document.querySelectorAll('.review-suggested button, .review-suggested a').length"), 0)
            self.assertIn(say("stage.waiting"), page.text("#page"))
            self.assertEqual(page.js("[...document.querySelectorAll('.review-answer[aria-pressed=true]')].length"), 0)
            self.assertEqual(page.errors, [])


if __name__ == "__main__":
    unittest.main()
