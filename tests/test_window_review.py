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

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests")]

from kazproof.app import comparing, searching, showing
from kazproof.domain import records as r
from kazproof.interfaces.window import server
from kazproof.project import load_project
from kazproof.report.texts import VALUES
from kazproof.storage.store import Store
from support.browser import CHROME, Browser
from support.desk import AR, KEPT, MARKED, SCRIPT, DeskCase
from support.office import docx, par, run
from support.models import AssistCase, Fake, quoting
from support.window import WindowCase

TEXTS = {x: json.loads((server.WEB / "texts" / f"review.{x}.json").read_text(encoding="utf-8")) for x in ("en", "ar")}
PAGE = (server.WEB / "pages" / "review.js").read_text(encoding="utf-8")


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
                for part in ("A chair costs 9 EUR.", "A chair costs 7 EUR.", {"en": "policy:lending.md, line 3", "ar": "policy:lending.md، السطر 3"}[language], say("side.earlier", language), say("earlier.unverified", language), say("why.earlier", language)):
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
        self.assertEqual((self.heading(), self.page.js("getComputedStyle(document.querySelector('.review-said')).direction")), (say("relation.conflict", "ar"), "ltr"))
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
