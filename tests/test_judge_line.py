"""What waits for the judge is read once. After an answer only what it touched is read again, and that has to be the same as if everything was read anew."""
from __future__ import annotations

from collections import Counter
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import replace
from pathlib import Path
import re
import sys
from typing import Any
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests")]

from kazproof.app import judge_answers, judge_queue, judge_sheets
from kazproof.app.auditing import assessor
from kazproof.app.following import last_evaluation
from kazproof.app.judge_queue import Line, Maker, Wait
from kazproof.app.workspace import open_store
from kazproof.project import load_project
from kazproof.storage.store import Store
from support import models
import test_judge_across
import test_judge_again
import test_judge_code

FREE, PAID = test_judge_across.FREE, test_judge_across.PAID


def flat(w: Wait) -> tuple[Any, ...]:
    return w.id, w.kind, w.asks, w.occurrence, [d.ref for d in w.decisions], [c.ref for c in w.comparisons], w.finding and w.finding.ref, w.cause, w.again, w.grade


def told(line: Line) -> list[Any]:
    return [[flat(w) for w in line.queue(False)], [flat(w) for w in line.queue(True)], list(line.undecided()[0]), line.undecided()[1], line.versions()]


def anew(store: Store) -> Line:
    line = Line(store)
    line._read()
    return line


@contextmanager
def compared(test: unittest.TestCase) -> Iterator[Counter[str]]:
    """Each time that somebody asks what waits, or for the pages, the answer is held against one that was read from the beginning."""
    seen: Counter[str] = Counter()
    look, pages, busy = Line.look, judge_sheets.Book.look, []

    def looked(line: Line) -> None:
        before = line.reads
        look(line)
        if busy:
            return
        seen["read"] += line.reads - before
        busy.append(1)
        try:
            for one, other, name in zip(told(line), told(anew(line.store)), ("queue", "every", "undecided", "fresh", "versions")):
                test.assertEqual(one, other, name)
            seen["looks"] += 1
            seen["followed"] = max(seen["followed"], len(line.changes))
        finally:
            busy.pop()

    def paged(book: judge_sheets.Book) -> judge_sheets.Book:
        pages(book)
        if not busy:
            busy.append(1)
            try:
                other = judge_sheets.Book(book.store, book.project, Maker(book.store, book.project, assessor(book.store, book.project, book.maker.worker.moment)))
                for name in other.pages():
                    test.assertEqual(repr(book.sheet(name)), repr(other.sheet(name)), name)
                seen["pages"] += 1
            finally:
                busy.pop()
        return book

    with patch.object(Line, "look", looked), patch.object(judge_sheets.Book, "look", paged):
        yield seen


class RunTests(test_judge_again.JobCase):
    """A run of a permitted model with every kind of answer."""

    one, slips, BAD = test_judge_again.AgainTests.one, test_judge_again.AgainTests.slips, test_judge_again.AgainTests.BAD

    def everything(self, request) -> dict:
        names = {m[2]: m[1] for m in re.finditer(r'^\[(Q\d+)\] (?:\S+ )?"(.*?)"(?:  |$)', request.material, re.M)}
        find = lambda words: next((q for said, q in names.items() if words in said), None)  # noqa: E731
        if "=== THE PAGE ===" not in request.material:
            return {"package": "", "wrong": [{"q": [find("Box 1"), find("Box 2")], "reason": "Both cannot be true.", "verdict": "conflict", "severity": "High"}]}
        if find("30 days") is None:
            return self.undecided(request)
        rule = lambda words: [{"file": "rules/rules.md", "quote": words}]  # noqa: E731
        said = self.slips(request, self.BAD)
        if "not taken:" in request.material:
            return said
        said["supported"] = [{"q": [find("Delivery takes")], "proof": rule("Delivery takes 3 working days.")}]
        said["wrong"].append({"q": [find("green ribbon")], "verdict": "different", "reason": "The Arabic page says nothing about it.", "proof": [{"file": "A", "quote": "Every parcel has a green ribbon."}], "change": "B", "severity": "Low", "cause": ""})
        taken = {q for x in (*said["wrong"], *said["supported"]) for q in ([x["q"]] if isinstance(x["q"], str) else x["q"])}
        return {**said, "undecided": [q for q in said["undecided"] if q not in taken]}

    def test_every_kind_of_answer(self):
        with compared(self) as seen:
            done = self.go(models.Fake(self.everything), "--jobs", "2", code=0)
        self.assertEqual({x["verdict"] for x in done["items"] if x["state"] == "stored"} & {"contradicted", "supported", "different", "insufficient", "conflict"}, {"contradicted", "supported", "different", "insufficient", "conflict"})
        self.assertEqual((done["asked_again"] > 0, done["left"]["total"]), (True, 0))
        self.assertEqual(seen["read"], 1)
        self.assertGreater(seen["followed"], 7)
        self.assertGreater(seen["pages"], 7)

    def test_a_change_that_is_missed_would_be_seen(self):
        with compared(self), patch.object(Line, "_touching", lambda self, ident: set()), self.assertRaises(AssertionError):
            self.go(models.Fake(self.everything), "--jobs", "1")


class RoundTests(test_judge_code.CodeCase):
    go, said = test_judge_code.RoundTests.go, test_judge_code.RoundTests.said

    def test_the_second_round_and_a_slip_in_it(self):
        def answer(request):
            told = self.said(request)
            for x in told["wrong"] if "not taken:" not in request.material else ():
                x["proof"][0]["quote"] = "TRIES = 6"
            return told
        with compared(self) as seen:
            done, requests = self.go(answer)
        self.assertEqual((len(requests), done["left"]["total"], seen["read"]), (3, 0, 1))


class BetweenTests(test_judge_again.PageCase):
    """Somebody else works at the same time."""

    @contextmanager
    def opened(self) -> Iterator[tuple[Store, Any, judge_sheets.Book]]:
        project = load_project(self.config)
        with open_store(project, readonly=False) as store:
            yield store, project, judge_sheets.Book(store, project, Maker(store, project, assessor(store, project, last_evaluation(store)["moment"])))

    def ribbon(self) -> str:
        return next(f["id"] for f in self.findings().values() if f["type"].startswith("translation/") and "ribbon." in f["title"])

    def place(self, words: str) -> str:
        return next(x["occurrence"] for x in self.result("statements", self.config, code=None)["statements"] if words in x["text"])

    def test_a_person_answers_before_and_after_the_judge(self):
        page, place, ribbon = self.page(), self.place("30 days"), self.ribbon()
        with compared(self), self.opened() as (store, project, book):
            [first] = [w for w in book.look().line.queue(False) if w.id == place]
            self.cli("review", "accept", self.config, first.comparisons[0].id, "--reason", "it is wrong", "--actor", "Sam", code=None)
            self.assertNotIn(first.comparisons[0].id, [c.id for w in judge_queue.queue(store) for c in w.comparisons])
            self.cli("review", "triage", self.config, ribbon, "--status", "triaged", "--reason", "it is one", "--actor", "Sam")
            book.look()
            self.assertNotIn(ribbon, [w.id for w in judge_queue.queue(store)])
            with store.together():
                judge_answers.keep(store, project, [self.reply(page)], "Judge One", joined=True, book=book)
            book.look()
            self.assertIn(place, [w.id for w in judge_queue.queue(store, judged_too=True)])
            self.assertEqual((judge_queue.queue(store), book.line.reads), ([], 1))
            self.cli("watch", self.config, code=None)
            self.cli("review", "decide", self.config, place, "--verdict", "insufficient", "--reason", "I read it", "--actor", "Sam")
            self.assertNotIn(place, [w.id for w in judge_queue.queue(store, judged_too=True)])

    def test_another_judge(self):
        page = self.page()
        with compared(self), self.opened() as (store, _, book):
            self.give(self.reply(page), "Judge Two")
            self.assertEqual((judge_queue.queue(book.look().store), book.line.reads), ([], 1))

    def test_a_difference_that_is_over_leaves_its_page(self):
        ribbon = self.ribbon()
        with compared(self), self.opened() as (store, _, book):
            asked = lambda: {h.wait for q in book.look().sheet("guide/returns.md").asked for h in q.hung}  # noqa: E731
            self.assertIn(ribbon, asked())
            with store.change("test", actor="Sam", reason="It is over") as change:
                change.put(replace(store.get(ribbon), rev=store.get(ribbon).rev + 1, status="awaiting_verification"))
            with patch.object(judge_sheets, "KIND_OF", {}), patch.object(Line, "naming", lambda self, ident: set()), self.assertRaises(AssertionError):
                asked()
        with compared(self), self.opened() as (store, _, book):
            self.assertNotIn(ribbon, {h.wait for q in book.look().sheet("guide/returns.md").asked for h in q.hung})

    def test_the_documents_change(self):
        with compared(self), self.opened() as (store, _, book):
            before = {w.id for w in judge_queue.queue(store)}
            self.write("guide/returns.md", (self.config.parent / "guide/returns.md").read_text("utf-8").replace("3 working days", "4 working days"))
            self.cli("watch", self.config, code=None)
            self.assertIn("4 working days", " ".join(q.text for q in book.look().sheet("guide/returns.md").asked))
            self.assertNotEqual({w.id for w in judge_queue.queue(store)}, before)
            self.assertGreater(book.line.reads, 1)

    def test_a_step_that_was_taken_back(self):
        page = self.page()
        with compared(self), self.opened() as (store, project, book):
            before = [flat(w) for w in judge_queue.queue(store)]
            with self.assertRaises(KeyError), store.together():
                judge_answers.keep(store, project, [self.reply(page)], "Judge One", joined=True, book=book)
                self.assertEqual(judge_queue.queue(store), [])
                raise KeyError
            book.look()
            self.assertEqual([flat(w) for w in judge_queue.queue(store)], before)
            self.assertGreater(book.line.reads, 1)


class ReadTests(test_judge_again.JobCase):
    """Reads are counted and not seconds."""

    @contextmanager
    def counted(self) -> Iterator[Counter[str]]:
        reads: Counter[str] = Counter()
        decode, heads = Store._decode, Store.heads

        def decoded(store, body, checksum, ref):
            reads["records"] += 1
            return decode(store, body, checksum, ref)

        def listed(store, kind, **fields):
            reads[kind] += not {k: v for k, v in fields.items() if k != "without"}
            return heads(store, kind, **fields)
        with patch.object(Store, "_decode", decoded), patch.object(Store, "heads", listed):
            yield reads

    def pages(self, count: int) -> None:
        for n in range(count):
            self.write(f"guide/more{n}.md", f"# More\n\nBox {n} holds {n + 2} cups.\n")
        self.cli("watch", self.config, code=None)

    def one_more(self) -> tuple[int, Counter[str]]:
        """Records that a run reads for one more page, and how often it went through all records of a kind."""
        with self.counted() as few:
            self.go(models.Fake(self.undecided), "--limit", "4", "--jobs", "1", code=None)
        with self.counted() as many:
            self.go(models.Fake(self.undecided), "--limit", "10", "--jobs", "1", code=None)
        return (many["records"] - few["records"]) // 6, many

    def test_a_page_costs_the_same_in_a_large_project(self):
        self.pages(30)
        small, _ = self.one_more()
        self.pages(120)
        large, reads = self.one_more()
        self.assertLess(large, small * 1.4)  # Four times as many pages stand there. What differs is which of them come first.
        self.assertEqual({k: reads[k] for k in ("occurrence", "decision", "comparison", "finding")}, dict.fromkeys(("occurrence", "decision", "comparison", "finding"), 1))

    def test_one_command_reads_it_once(self):
        with self.counted() as reads:
            told = self.page()
        self.assertEqual((reads["occurrence"], reads["decision"], reads["comparison"], reads["finding"]), (1, 1, 1, 1))
        with self.counted() as reads:
            self.give(self.reply(told))
        self.assertEqual((reads["occurrence"], reads["decision"], reads["comparison"], reads["finding"]), (1, 1, 1, 1))


if __name__ == "__main__":
    unittest.main()
